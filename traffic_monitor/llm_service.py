"""Trợ lý AI dạng hỏi đáp (API tương thích OpenAI, mặc định Groq).

Chỉ gọi API khi người dùng đặt câu hỏi. Mỗi câu hỏi được gửi kèm "số liệu hiện tại" của hệ thống để AI trả lời có căn cứ.
Số giây đèn xanh luôn do công thức (signal_advisor) tính; AI chỉ trích dẫn và giải thích.
"""
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request

from . import config

THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

SYSTEM_PROMPT = (
    "Bạn là trợ lý giao thông trong ứng dụng giám sát một ngã tư có 2 cung đường vuông góc "
    "(nhánh đối diện của mỗi cung có pha đèn giống hệt). "
    "Ở đầu mỗi câu hỏi bạn nhận 'Số liệu hiện tại' của hệ thống. Chỉ trả lời dựa trên số liệu đó; "
    "nếu chưa đủ dữ liệu thì nói rõ là chưa đủ. "
    "Số giây đèn xanh do công thức của hệ thống tính: bạn chỉ trích dẫn và giải thích, không tự đưa ra con số khác. "
    "PCU là đơn vị quy đổi xe (1 xe máy = 1). "
    "Trả lời bằng tiếng Việt, ngắn gọn (tối đa 5 câu), văn bản thuần, không dùng markdown."
)

TYPE_VN = {"motorbike": "xe máy", "car": "ô tô", "bus": "bus", "truck": "xe tải"}
STATE_VN = {"running": "đang chạy", "stopped": "đã dừng", "error": "lỗi",
            "loading": "đang nạp", "idle": "chưa chạy"}


class ChatError(Exception):
    """Lỗi khi hỏi AI; thông báo tiếng Việt để hiển thị trực tiếp (không chứa khóa API)."""


class ChatService:
    def __init__(self, api_key=None, base_url=None, model=None, timeout=None, max_tokens=None,
                 history_turns=None, cooldown=None, clock=time.monotonic, runner=None):
        self.api_key = config.LLM_API_KEY if api_key is None else api_key
        self.base_url = (base_url or config.LLM_BASE_URL).rstrip("/")
        self.model = model or config.LLM_MODEL
        self.timeout = timeout or config.LLM_TIMEOUT_SECONDS
        self.max_tokens = max_tokens or config.LLM_MAX_TOKENS
        self.history_turns = config.CHAT_HISTORY_TURNS if history_turns is None else history_turns
        self.cooldown = config.CHAT_COOLDOWN_SECONDS if cooldown is None else cooldown
        self._clock = clock
        self._spawn = runner or self._spawn_thread
        self._lock = threading.Lock()
        self._busy = False
        self._last_send = None
        self._result = None
        self.history = []                # các cặp câu hỏi gốc và câu trả lời gần nhất

    @property
    def enabled(self):
        return bool(self.api_key)

    @property
    def busy(self):
        return self._busy

    @staticmethod
    def _spawn_thread(fn):
        threading.Thread(target=fn, daemon=True).start()

    # ---------------- soạn nội dung ----------------
    @staticmethod
    def format_context(snapshot):
        """Biến ảnh chụp số liệu hiện tại (dict từ MonitorTab.context_snapshot) thành đoạn văn gửi kèm."""
        s = snapshot or {}
        w, b = s.get("window_buckets", 0), s.get("bucket_seconds", 0)
        lines = [f"Cửa sổ so sánh: trung bình {w} mốc x {b} giây ({w * b / 60:g} phút)."]
        for rid, r in sorted(s.get("routes", {}).items()):
            types = ", ".join(f"{TYPE_VN.get(k, k)} {v}" for k, v in (r.get("by_class") or {}).items())
            lines.append(
                f"{r.get('name', f'Cung đường {rid}')}: {STATE_VN.get(r.get('state'), r.get('state'))}; "
                f"PCU/phút trung bình = {r.get('pcu_per_min', 0):.1f} (đã có {r.get('buckets_ready', 0)}/{w} mốc); "
                f"đã qua vạch {r.get('total', 0)} xe ({types}); xe đang tiến ra trong khung hình: {r.get('active', 0)}.")
        a, th = s.get("advice", {}), s.get("thresholds", {})
        if not a.get("ready"):
            lines.append("Chênh lệch: chưa đủ dữ liệu để so sánh (cần chạy cả 2 camera và đủ số mốc).")
        elif a.get("imbalance_pct") is None:
            lines.append(f"Chênh lệch: chưa so sánh vì tổng lưu lượng thấp (dưới {th.get('min_total_pcu')} PCU/phút).")
        else:
            verdict = "vượt" if a.get("triggered") else "chưa vượt"
            heavier = f", Cung {a['heavier_route']} đông hơn" if a.get("heavier_route") else ""
            lines.append(f"Chênh lệch lưu lượng: {a['imbalance_pct']:.0f}% ({verdict} ngưỡng "
                         f"{th.get('imbalance_pct')}%){heavier}.")
            if a.get("triggered"):
                lines.append(f"Kết quả công thức chia thời gian xanh (giữ nguyên chu kỳ): "
                             f"Cung 1 = {a['green_1']}s, Cung 2 = {a['green_2']}s.")
        lt = s.get("lights", {})
        lines.append(f"Đèn mô phỏng mặc định: xanh {lt.get('green_1')}s / {lt.get('green_2')}s, vàng {lt.get('yellow')}s, "
                     f"đỏ chung {lt.get('all_red')}s, chu kỳ {lt.get('cycle')}s.")
        return "\n".join(lines)

    @staticmethod
    def clean(text):
        """Bỏ phần 'suy nghĩ' <think>...</think>, ký tự markdown và dòng trống thừa."""
        text = THINK_RE.sub("", text or "")
        if "<think>" in text.lower():          # bị cắt giữa chừng, chưa có câu trả lời
            return ""
        text = re.sub(r"[*`#]", "", text)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def _build_messages(self, question, snapshot):
        with self._lock:
            history = list(self.history)
        content = f"Số liệu hiện tại:\n{self.format_context(snapshot)}\n\nCâu hỏi: {question}"
        return ([{"role": "system", "content": SYSTEM_PROMPT}] + history
                + [{"role": "user", "content": content}])

    def _remember(self, question, reply):
        with self._lock:
            self.history += [{"role": "user", "content": question},
                             {"role": "assistant", "content": reply}]
            self.history = self.history[-2 * self.history_turns:] if self.history_turns > 0 else []

    def clear(self):
        with self._lock:
            self.history = []
            self._result = None

    # ---------------- gọi API ----------------
    def _post(self, payload):
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     "User-Agent": "Mozilla/5.0"},
            method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        return result["choices"][0]["message"]["content"] or ""

    @staticmethod
    def _http_message(code):
        if code in (401, 403):
            return "Khóa API không hợp lệ hoặc không có quyền (kiểm tra LLM_API_KEY trong .env)."
        if code == 429:
            return "Đã hết hạn mức gọi API tạm thời, hãy thử lại sau ít phút."
        if code in (400, 404):
            return f"Yêu cầu bị từ chối (HTTP {code}), kiểm tra LLM_MODEL và LLM_BASE_URL trong .env."
        if code >= 500:
            return f"Dịch vụ AI đang gặp sự cố (HTTP {code}), hãy thử lại sau."
        return f"Lỗi HTTP {code} khi gọi dịch vụ AI."

    def _complete(self, messages):
        payload = {"model": self.model, "messages": messages,
                   "max_tokens": self.max_tokens, "temperature": 0.3}
        try:
            raw = self._post(payload)
        except urllib.error.HTTPError as exc:
            raise ChatError(self._http_message(exc.code)) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ChatError("Dịch vụ AI phản hồi quá lâu, hãy thử lại.") from None
            raise ChatError("Không kết nối được tới dịch vụ AI (kiểm tra mạng).") from None
        except (TimeoutError, socket.timeout):
            raise ChatError("Dịch vụ AI phản hồi quá lâu, hãy thử lại.") from None
        except (KeyError, IndexError, ValueError, TypeError):
            raise ChatError("AI trả về dữ liệu không đúng định dạng.") from None
        except Exception as exc:
            raise ChatError(f"Lỗi khi gọi AI ({type(exc).__name__}).") from None
        reply = self.clean(raw)
        if not reply:
            raise ChatError("AI không trả về nội dung (hãy hỏi lại hoặc đổi LLM_MODEL trong .env).")
        return reply

    def ask_sync(self, question, snapshot):
        """Gửi và chờ câu trả lời (dùng cho script kiểm tra). Ném ChatError nếu lỗi."""
        reply = self._complete(self._build_messages(question, snapshot))
        self._remember(question, reply)
        return reply

    # ---------------- dùng từ giao diện (không chặn) ----------------
    def ask(self, question, snapshot):
        """Gửi câu hỏi ở luồng nền. Trả về (True, "") nếu đã nhận, hoặc (False, lý do) nếu chưa gửi được."""
        question = (question or "").strip()
        if not question:
            return False, "Hãy nhập câu hỏi."
        if not self.enabled:
            return False, "Chưa cấu hình LLM_API_KEY trong .env."
        now = self._clock()
        with self._lock:
            if self._busy:
                return False, "AI đang trả lời câu trước, vui lòng đợi."
            if self._last_send is not None and now - self._last_send < self.cooldown:
                return False, "Bạn hỏi hơi nhanh, hãy đợi vài giây."
            self._busy = True
            self._last_send = now
        self._spawn(lambda: self._worker(question, snapshot))
        return True, ""

    def _worker(self, question, snapshot):
        try:
            result = ("ok", self.ask_sync(question, snapshot))
        except ChatError as exc:
            result = ("error", str(exc))
        except Exception as exc:
            result = ("error", f"Lỗi không xác định ({type(exc).__name__}).")
        with self._lock:
            self._result = result
            self._busy = False

    def take_result(self):
        """Lấy kết quả của câu hỏi vừa xong: ("ok", câu trả lời) hoặc ("error", thông báo); None nếu chưa có."""
        with self._lock:
            result, self._result = self._result, None
        return result
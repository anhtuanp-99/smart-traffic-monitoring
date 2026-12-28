"""Kiểm thử trợ lý AI hỏi đáp (dùng phản hồi giả, không gọi API thật):
python -m unittest tests.test_llm_service -v"""
import json
import unittest
import urllib.error
from unittest import mock

from traffic_monitor import config
from traffic_monitor.llm_service import SYSTEM_PROMPT, ChatError, ChatService
from traffic_monitor.signal_advisor import advise

KEY = "khoa-gia-123"


def snapshot(triggered=True):
    a = advise(103.3, 58.0) if triggered else advise(50, 45)
    return {
        "window_buckets": 5, "bucket_seconds": 60,
        "routes": {
            1: {"name": "Cung đường 1", "state": "running", "pcu_per_min": 103.3, "buckets_ready": 5,
                "total": 120, "by_class": {"motorbike": 100, "car": 15, "bus": 2, "truck": 3}, "active": 7},
            2: {"name": "Cung đường 2", "state": "stopped", "pcu_per_min": 58.0, "buckets_ready": 3,
                "total": 60, "by_class": {"motorbike": 50, "car": 8, "bus": 1, "truck": 1}, "active": 0}},
        "advice": {"ready": True, "triggered": a.triggered, "heavier_route": a.heavier_route,
                   "imbalance_pct": a.imbalance_pct, "pcu_route_1": a.pcu_route_1,
                   "pcu_route_2": a.pcu_route_2, "green_1": a.green_1, "green_2": a.green_2},
        "lights": {"green_1": 35, "green_2": 35, "yellow": 3, "all_red": 2, "cycle": 80},
        "thresholds": {"imbalance_pct": 30, "min_total_pcu": 10},
    }


def make(**kw):
    kw.setdefault("api_key", KEY)
    kw.setdefault("base_url", "https://example.test/v1")
    kw.setdefault("model", "m-test")
    kw.setdefault("cooldown", 0)
    kw.setdefault("runner", lambda fn: fn())             # chạy đồng bộ cho dễ kiểm thử
    return ChatService(**kw)


class ContextAndCleanTest(unittest.TestCase):
    def test_format_context_has_key_numbers(self):
        text = ChatService.format_context(snapshot())
        for part in ("5 mốc x 60 giây (5 phút)", "103.3", "58.0", "đã có 5/5 mốc", "đã có 3/5 mốc",
                     "xe máy 100", "ô tô 15", "đã dừng", "Cung 1 đông hơn", "ngưỡng 30%",
                     "Cung 1 = 45s, Cung 2 = 25s", "xanh 35s / 35s", "chu kỳ 80s"):
            self.assertIn(part, text)

    def test_format_context_without_suggestion(self):
        text = ChatService.format_context(snapshot(triggered=False))
        self.assertIn("chưa vượt ngưỡng", text)
        self.assertNotIn("Kết quả công thức", text)

    def test_format_context_not_ready_and_low_traffic(self):
        s = snapshot()
        s["advice"] = {"ready": False}
        self.assertIn("chưa đủ dữ liệu", ChatService.format_context(s))
        s["advice"] = {"ready": True, "imbalance_pct": None, "triggered": False}
        self.assertIn("tổng lưu lượng thấp", ChatService.format_context(s))

    def test_clean(self):
        self.assertEqual(ChatService.clean("<think>nghĩ\nlung tung</think>\n**Xin** chào\n\n\n\nbạn"),
                         "Xin chào\n\nbạn")
        self.assertEqual(ChatService.clean("<think>bị cắt giữa chừng"), "")
        self.assertEqual(ChatService.clean(None), "")


class AskTest(unittest.TestCase):
    def test_disabled_and_empty_question(self):
        with mock.patch.object(ChatService, "_post") as post:
            self.assertEqual(make(api_key="").ask("xin chào", snapshot())[0], False)
            self.assertIn("LLM_API_KEY", make(api_key="").ask("xin chào", snapshot())[1])
            self.assertEqual(make().ask("   ", snapshot()), (False, "Hãy nhập câu hỏi."))
            post.assert_not_called()

    def test_success_flow_and_history(self):
        svc = make()
        with mock.patch.object(ChatService, "_post", return_value="<think>..</think> **Cung 1** đông hơn.") as post:
            self.assertEqual(svc.ask("Cung nào đông hơn?", snapshot()), (True, ""))
        self.assertEqual(svc.take_result(), ("ok", "Cung 1 đông hơn."))
        self.assertIsNone(svc.take_result())                       # lấy xong thì hết
        self.assertFalse(svc.busy)
        self.assertEqual([m["role"] for m in svc.history], ["user", "assistant"])
        sent = post.call_args[0][0]["messages"]
        self.assertEqual(sent[0], {"role": "system", "content": SYSTEM_PROMPT})
        self.assertIn("Số liệu hiện tại:", sent[-1]["content"])
        self.assertIn("Câu hỏi: Cung nào đông hơn?", sent[-1]["content"])
        self.assertEqual(svc.history[0]["content"], "Cung nào đông hơn?")   # lịch sử chỉ giữ câu hỏi gốc

    def test_history_is_trimmed_and_sent_with_next_question(self):
        svc = make(history_turns=2)
        with mock.patch.object(ChatService, "_post", side_effect=[f"trả lời {i}" for i in range(4)]) as post:
            for i in range(4):
                svc.ask(f"câu {i}", snapshot())
                svc.take_result()
        self.assertEqual(len(svc.history), 4)                      # 2 lượt gần nhất
        self.assertEqual(svc.history[0]["content"], "câu 2")
        last_sent = post.call_args_list[-1][0][0]["messages"]
        self.assertEqual(len(last_sent), 1 + 4 + 1)                # system + 2 lượt cũ + câu mới
        svc.clear()
        self.assertEqual(svc.history, [])

    def test_busy_and_cooldown(self):
        pending, now = [], [100.0]
        svc = make(cooldown=3, clock=lambda: now[0], runner=pending.append)
        self.assertEqual(svc.ask("a", snapshot()), (True, ""))
        self.assertIn("đang trả lời", svc.ask("b", snapshot())[1])            # đang chờ câu trước
        with mock.patch.object(ChatService, "_post", return_value="ok ok"):
            pending.pop()()                                                    # câu trước xong
        svc.take_result()
        self.assertIn("hơi nhanh", svc.ask("c", snapshot())[1])               # chưa đủ giãn cách
        now[0] += 3.1
        self.assertEqual(svc.ask("d", snapshot()), (True, ""))

    def test_errors_do_not_leak_key_or_touch_history(self):
        cases = [
            (urllib.error.HTTPError("u", 401, "x", {}, None), "Khóa API không hợp lệ"),
            (urllib.error.HTTPError("u", 429, "x", {}, None), "hết hạn mức"),
            (urllib.error.HTTPError("u", 404, "x", {}, None), "LLM_MODEL"),
            (urllib.error.HTTPError("u", 503, "x", {}, None), "gặp sự cố"),
            (urllib.error.URLError("mất mạng"), "kiểm tra mạng"),
            (urllib.error.URLError(TimeoutError()), "quá lâu"),
            (TimeoutError(), "quá lâu"),
            (KeyError("choices"), "không đúng định dạng"),
            (RuntimeError("boom"), "RuntimeError"),
        ]
        for exc, expected in cases:
            svc = make()
            with mock.patch.object(ChatService, "_post", side_effect=exc):
                svc.ask("hỏi", snapshot())
            kind, message = svc.take_result()
            self.assertEqual(kind, "error")
            self.assertIn(expected, message)
            self.assertNotIn(KEY, message)
            self.assertEqual(svc.history, [])
            self.assertFalse(svc.busy)

    def test_empty_reply_is_error(self):
        svc = make()
        with mock.patch.object(ChatService, "_post", return_value="<think>chỉ nghĩ</think>"):
            svc.ask("hỏi", snapshot())
        kind, message = svc.take_result()
        self.assertEqual(kind, "error")
        self.assertIn("không trả về nội dung", message)

    def test_ask_sync_raises_chat_error(self):
        with mock.patch.object(ChatService, "_post", side_effect=urllib.error.URLError("x")):
            with self.assertRaises(ChatError):
                make().ask_sync("hỏi", snapshot())

    def test_request_format(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = json.dumps({"choices": [{"message": {"content": "Chào bạn, tôi sẵn sàng."}}]}).encode("utf-8")
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen:
            reply = make().ask_sync("Tình hình thế nào?", snapshot())
        self.assertEqual(reply, "Chào bạn, tôi sẵn sàng.")
        request = urlopen.call_args[0][0]
        self.assertTrue(request.full_url.endswith("/v1/chat/completions"))
        self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
        self.assertEqual(request.get_header("User-agent"), "Mozilla/5.0")
        body = json.loads(request.data)
        self.assertEqual((body["model"], body["max_tokens"]), ("m-test", config.LLM_MAX_TOKENS))
        self.assertEqual(body["messages"][0]["role"], "system")
        self.assertIn("Tình hình thế nào?", body["messages"][-1]["content"])


if __name__ == "__main__":
    unittest.main()
"""Tab Giám sát: 2 cung đường, 2 đèn mô phỏng và thanh lưu lượng / độ chênh lệch."""
import time

import customtkinter as ctk

from .. import config
from ..exporter import export_json_log
from ..signal_advisor import Advice, advise
from ..signal_controller import SignalController
from .camera_panel import CameraPanel

ALERT_BG = ("#FFF4CE", "#4A3B00")     # (sáng, tối): nền thanh dưới khi chênh lệch vượt ngưỡng
ALERT_FG = ("#5C4400", "#FFE08A")
ASK_QUESTION = "Cung nào đang đông hơn, vì sao, và nên chỉnh đèn thế nào?"


def event_text(a):
    """Câu mô tả tình trạng so sánh (chỉ nêu số liệu, KHÔNG nêu đề xuất chỉnh đèn)."""
    if not a.ready:
        return a.message
    if a.imbalance_pct is None:
        return f"Lưu lượng thấp (dưới {config.MIN_TOTAL_PCU_PER_MIN} PCU/phút), chưa so sánh."
    if a.triggered:
        return f"Cung {a.heavier_route} đông hơn {a.imbalance_pct:.0f}% (vượt ngưỡng {config.IMBALANCE_TRIGGER_PCT}%)."
    return f"Hai cung đường cân bằng (chênh {a.imbalance_pct:.0f}%, ngưỡng {config.IMBALANCE_TRIGGER_PCT}%)."


class MonitorTab(ctk.CTkFrame):
    def __init__(self, master, writer=None, on_ask_ai=None):
        super().__init__(master, fg_color="transparent")
        self.writer = writer
        self.on_ask_ai = on_ask_ai              # gọi khi bấm nút "Hỏi AI": on_ask_ai(câu hỏi)
        self.controller = SignalController()
        self.controller.start()
        self.advice = Advice.waiting("Chạy cả 2 camera để bắt đầu so sánh lưu lượng.")

        self.grid_columnconfigure((0, 1), weight=1)
        self.grid_rowconfigure(0, weight=1)     # hàng cung đường giãn theo cửa sổ
        self.panels = {rid: CameraPanel(self, rid, on_bucket=self._on_bucket)
                       for rid in config.ROUTES}
        for col, rid in enumerate(sorted(self.panels)):
            self.panels[rid].grid(row=0, column=col, sticky="nsew", padx=6, pady=(6, 4))
        self._build_bar()

        self._last_advice_update = 0.0
        self._last_export = time.time()
        self._had_activity = False
        self._after_id = self.after(config.UI_REFRESH_MS, self._tick)

    def _build_bar(self):
        bar = ctk.CTkFrame(self)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 6))
        bar.grid_columnconfigure(0, weight=1)
        self.bar = bar
        self._bar_default = bar.cget("fg_color")
        self.flow_label = ctk.CTkLabel(bar, text="", anchor="w")
        self.flow_label.grid(row=0, column=0, sticky="ew", padx=12, pady=(8, 0))
        self.event_label = ctk.CTkLabel(bar, text="", anchor="w", justify="left",
                                        font=ctk.CTkFont(size=14, weight="bold"), wraplength=1300)
        self.event_label.grid(row=1, column=0, sticky="ew", padx=12)
        self._event_default_color = self.event_label.cget("text_color")
        self.lights_label = ctk.CTkLabel(bar, text="", anchor="w")
        self.lights_label.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 8))
        self.ask_button = ctk.CTkButton(bar, text="Hỏi AI", width=100, command=self._ask_ai)
        self.ask_button.grid(row=0, column=1, rowspan=3, padx=12, pady=8, sticky="e")
        self.ask_button.grid_remove()           # chỉ hiện khi chênh lệch vượt ngưỡng

    def _ask_ai(self):
        if self.on_ask_ai is not None:
            self.on_ask_ai(ASK_QUESTION)

    # ---------------- ghi CSDL (gọi từ luồng camera) ----------------
    def _on_bucket(self, route_id, bucket):
        if self.writer is not None and config.DB_WRITE_STATS:
            self.writer.submit_bucket(route_id, bucket)

    # ---------------- số liệu ----------------
    def _statuses(self):
        return {rid: p.worker.status for rid, p in self.panels.items()}

    def context_snapshot(self):
        """Ảnh chụp số liệu hiện tại để gửi kèm mỗi câu hỏi cho trợ lý AI (chỉ số liệu tổng hợp)."""
        a, info = self.advice, self.controller.info()
        routes = {}
        for rid, s in self._statuses().items():
            routes[rid] = {"name": config.ROUTES[rid]["name"], "state": s.state,
                           "pcu_per_min": s.window_pcu_per_min, "buckets_ready": s.buckets_ready,
                           "total": s.total, "by_class": dict(s.by_class or {}), "active": s.active}
        return {
            "window_buckets": config.WINDOW_BUCKETS,
            "bucket_seconds": config.BUCKET_SECONDS,
            "routes": routes,
            "advice": {"ready": a.ready, "triggered": a.triggered, "heavier_route": a.heavier_route,
                       "imbalance_pct": a.imbalance_pct, "pcu_route_1": a.pcu_route_1,
                       "pcu_route_2": a.pcu_route_2, "green_1": a.green_1, "green_2": a.green_2},
            "lights": {"green_1": info["green_seconds"]["route_1"], "green_2": info["green_seconds"]["route_2"],
                       "yellow": info["yellow_seconds"], "all_red": info["all_red_seconds"],
                       "cycle": info["cycle_seconds"]},
            "thresholds": {"imbalance_pct": config.IMBALANCE_TRIGGER_PCT,
                           "min_total_pcu": config.MIN_TOTAL_PCU_PER_MIN},
        }

    def _update_advice(self):
        st = self._statuses()
        s1, s2 = st[1], st[2]
        need = config.WINDOW_BUCKETS

        if s1.state != "running" or s2.state != "running":
            self.advice = Advice.waiting("Cần chạy cả 2 camera để so sánh lưu lượng.")
        elif s1.buckets_ready < need or s2.buckets_ready < need:
            self.advice = Advice.waiting(
                f"Đang thu thập dữ liệu: Cung 1 {s1.buckets_ready}/{need} mốc, "
                f"Cung 2 {s2.buckets_ready}/{need} mốc "
                f"(mỗi mốc {config.BUCKET_SECONDS}s).")
        else:
            self.advice = advise(s1.window_pcu_per_min, s2.window_pcu_per_min)

        a = self.advice
        if a.ready:
            pct = "-" if a.imbalance_pct is None else f"{a.imbalance_pct:.0f}%"
            self.flow_label.configure(text=(
                f"Lưu lượng TB {config.WINDOW_BUCKETS} mốc (PCU/phút): "
                f"Cung 1 = {a.pcu_route_1:.1f}  |  Cung 2 = {a.pcu_route_2:.1f}  |  Chênh lệch: {pct}"))
        else:
            self.flow_label.configure(text="Lưu lượng: chưa đủ dữ liệu")
        self.event_label.configure(text=event_text(a))
        if a.triggered:                          # nổi bật khi chênh lệch vượt ngưỡng, gợi ý nút Hỏi AI
            self.bar.configure(fg_color=ALERT_BG)
            self.event_label.configure(text_color=ALERT_FG)
            self.ask_button.grid()
        else:
            self.bar.configure(fg_color=self._bar_default)
            self.event_label.configure(text_color=self._event_default_color)
            self.ask_button.grid_remove()
        self.lights_label.configure(text=(
            f"Đèn mô phỏng: xanh {config.GREEN_DEFAULT_1}s / {config.GREEN_DEFAULT_2}s, "
            f"chu kỳ {self.controller.cycle}s."))

    # ---------------- vòng lặp giao diện ----------------
    def _tick(self):
        now = time.monotonic()
        for rid, panel in self.panels.items():
            panel.refresh()
            color, seconds = self.controller.get_display(rid, now)
            panel.update_signal(color, seconds)
            if panel.worker.is_active:
                self._had_activity = True

        if now - self._last_advice_update >= 0.5:
            self._last_advice_update = now
            self._update_advice()

        if time.time() - self._last_export >= config.EXPORT_INTERVAL_SECONDS:
            self._last_export = time.time()
            self._export_if_active()

        self._after_id = self.after(config.UI_REFRESH_MS, self._tick)

    def _export_if_active(self):
        if not any(p.worker.is_active for p in self.panels.values()):
            return
        export_json_log(self._statuses(), self.advice, self.controller.info())
        if self.writer is not None and config.DB_WRITE_STATS and self.advice.triggered:
            self.writer.submit_advice(self.advice)

    def shutdown(self):
        """Dừng vòng lặp, dừng camera và lưu báo cáo cuối (gọi khi đăng xuất hoặc đóng chương trình)."""
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None
        for p in self.panels.values():
            p.worker.stop()
        for p in self.panels.values():
            p.worker.join(2.0)
        if self._had_activity:
            export_json_log(self._statuses(), self.advice, self.controller.info())
            self._had_activity = False
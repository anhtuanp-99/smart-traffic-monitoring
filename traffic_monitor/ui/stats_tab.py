"""Tab Thống kê: số xe theo loại và cung đường, biểu đồ PCU theo giờ, lịch sử gợi ý."""
import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .. import config, stats_service

ALL_DAYS = "Tất cả các ngày"
BG, FG = "#FFFFFF", "#222222"
ROUTE_COLORS = {1: "#3B8ED0", 2: "#F59E0B"}
TYPE_TEXT = {"motorbike": "Xe máy", "car": "Ô tô", "bus": "Bus", "truck": "Tải"}


class StatsTab(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color="transparent")

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(top, text="Ngày:").pack(side="left")
        self.date_menu = ctk.CTkOptionMenu(top, values=[ALL_DAYS], width=170,
                                           command=lambda _value: self.refresh())
        self.date_menu.pack(side="left", padx=8)
        ctk.CTkButton(top, text="Làm mới", width=90, command=self.refresh).pack(side="left")
        self.info = ctk.CTkLabel(top, text="", anchor="w")
        self.info.pack(side="left", padx=12)

        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", padx=10, pady=4)
        cards.grid_columnconfigure((0, 1), weight=1)
        self.card_labels = {}
        for col, rid in enumerate(sorted(config.ROUTES)):
            card = ctk.CTkFrame(cards)
            card.grid(row=0, column=col, sticky="ew", padx=4)
            label = ctk.CTkLabel(card, text="", anchor="w", justify="left")
            label.pack(fill="x", padx=12, pady=8)
            self.card_labels[rid] = label

        self.fig = Figure(figsize=(8, 3.0), dpi=100, facecolor=BG)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=4)

        ctk.CTkLabel(self, text="Lịch sử gợi ý đèn gần đây", anchor="w",
                     font=ctk.CTkFont(weight="bold")).pack(fill="x", padx=12)
        self.suggestions = ctk.CTkTextbox(self, height=110)
        self.suggestions.pack(fill="x", padx=10, pady=(2, 8))

        self.refresh()

    # ------------------------------------------------------------------
    def _selected_date(self):
        value = self.date_menu.get()
        return None if value == ALL_DAYS else value

    def refresh(self):
        try:
            dates = stats_service.available_dates()
            values = [ALL_DAYS] + dates
            self.date_menu.configure(values=values)
            if self.date_menu.get() not in values:
                self.date_menu.set(dates[0] if dates else ALL_DAYS)
            date = self._selected_date()

            self._show_summary(stats_service.summary(date))
            self._draw_chart(stats_service.hourly(date))
            self._show_suggestions(stats_service.recent_suggestions())
            self.info.configure(text="")
        except Exception as exc:
            self.info.configure(text=f"Không đọc được CSDL: {exc}")

    def _show_summary(self, data):
        for rid, label in self.card_labels.items():
            entry = data.get(rid)
            name = config.ROUTES[rid]["name"]
            if entry is None:
                label.configure(text=f"{name}: chưa có dữ liệu")
                continue
            by = entry["by_type"]
            parts = "  ".join(f"{TYPE_TEXT.get(t, t)} {by.get(t, 0)}" for t in config.CLASS_NAMES.values())
            label.configure(text=f"{name}: {entry['vehicles']} xe  |  {entry['pcu']:.0f} PCU\n{parts}")

    def _draw_chart(self, data):
        ax = self.ax
        ax.clear()
        ax.set_facecolor(BG)
        hours = list(range(24))
        width = 0.38
        for i, rid in enumerate(sorted(config.ROUTES)):
            values = data.get(rid, {}).get("pcu", [0.0] * 24)
            offsets = [h + (i - 0.5) * width for h in hours]
            ax.bar(offsets, values, width=width, color=ROUTE_COLORS.get(rid, "#888888"),
                   label=config.ROUTES[rid]["name"])
        ax.set_xticks(hours)
        ax.set_xlim(-0.8, 23.8)
        ax.set_xlabel("Giờ trong ngày", color=FG)
        ax.set_ylabel("PCU", color=FG)
        ax.set_title("Lưu lượng theo giờ (PCU)", color=FG)
        ax.tick_params(colors=FG, labelsize=8)
        ax.grid(axis="y", color="#e3e3e3")
        ax.set_axisbelow(True)
        for spine in ax.spines.values():
            spine.set_color("#bbbbbb")
        legend = ax.legend(facecolor=BG, edgecolor="#cccccc")
        for text in legend.get_texts():
            text.set_color(FG)
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def _show_suggestions(self, rows):
        self.suggestions.configure(state="normal")
        self.suggestions.delete("1.0", "end")
        if not rows:
            self.suggestions.insert("end", "Chưa có gợi ý nào được ghi lại.")
        for r in rows:
            self.suggestions.insert(
                "end", f"{r['recorded_at']}  |  xanh {r['green_1']}s / {r['green_2']}s  |  {r['content']}\n")
        self.suggestions.configure(state="disabled")
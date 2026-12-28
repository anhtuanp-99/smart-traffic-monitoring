"""Khung điều khiển & hiển thị cho một cung đường (khung video tự giãn theo cửa sổ)."""
import tkinter as tk

import customtkinter as ctk
from PIL import Image, ImageTk

from .. import config
from ..camera_worker import CameraWorker
from ..signal_controller import GREEN, RED, YELLOW
from .signal_light import SignalLight

COLOR_TEXT = {RED: "Đỏ", YELLOW: "Vàng", GREEN: "Xanh"}
STATE_TEXT = {"idle": "Chưa chạy", "loading": "Đang nạp mô hình...",
              "stopped": "Đã dừng"}
VIDEO_SUFFIXES = {".mp4", ".avi", ".mov", ".mkv"}
SAMPLE_PLACEHOLDER = "Video mẫu"


class CameraPanel(ctk.CTkFrame):
    def __init__(self, master, route_id, on_bucket=None):
        super().__init__(master)
        self.route_id = route_id
        self.worker = CameraWorker(route_id, on_bucket=on_bucket)
        cfg = config.ROUTES[route_id]
        self._last_frame_id = -1
        self._photo = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)          # hàng khung video giãn theo cửa sổ

        # Hàng 0: tiêu đề
        ctk.CTkLabel(self, text=cfg["name"].upper(),
                     font=ctk.CTkFont(size=17, weight="bold")
                     ).grid(row=0, column=0, columnspan=3, pady=(10, 2))

        # Hàng 1: địa chỉ camera, video mẫu, Start/Stop
        self.entry = ctk.CTkEntry(
            self, placeholder_text="0 (webcam) | http://IP:8080/video | tên file video")
        self.entry.insert(0, cfg["default_source"])
        self.entry.grid(row=1, column=0, sticky="ew", padx=(10, 4), pady=4)

        videos = sorted(p.name for p in config.VIDEO_DIR.glob("*")
                        if p.suffix.lower() in VIDEO_SUFFIXES) if config.VIDEO_DIR.exists() else []
        self.sample_menu = ctk.CTkOptionMenu(
            self, values=videos or ["(chưa có video)"], width=150, command=self._on_pick_sample)
        self.sample_menu.set(SAMPLE_PLACEHOLDER)
        self.sample_menu.grid(row=1, column=1, padx=4, pady=4)

        self.button = ctk.CTkButton(self, text="Start", width=80, command=self._toggle)
        self.button.grid(row=1, column=2, padx=(4, 10), pady=4)

        # Hàng 2: trạng thái
        self.status_label = ctk.CTkLabel(self, text="Chưa chạy", anchor="w")
        self.status_label.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12)

        # Hàng 3: khung video (giãn theo cửa sổ; worker resize ảnh theo kích thước thật của khung)
        self.video_box = tk.Frame(self, bg="black")
        self.video_box.grid(row=3, column=0, columnspan=3, sticky="nsew", padx=10, pady=4)
        self.video_label = tk.Label(self.video_box, bg="black", fg="#9a9a9a",
                                    text="Chưa có hình", bd=0)
        self.video_label.place(relx=0.5, rely=0.5, anchor="center")
        self.video_box.bind("<Configure>", self._on_video_resize)

        # Hàng 4: thanh trượt vị trí vạch đếm
        slider_row = ctk.CTkFrame(self, fg_color="transparent")
        slider_row.grid(row=4, column=0, columnspan=3, sticky="ew", padx=10)
        slider_row.grid_columnconfigure(1, weight=1)
        self.line_label = ctk.CTkLabel(slider_row, width=190, anchor="w", text="")
        self.line_label.grid(row=0, column=0)
        self.slider = ctk.CTkSlider(slider_row, from_=0, to=100, number_of_steps=100,
                                    command=self._on_slider)
        self.slider.set(self.worker.count_line_pct)
        self.slider.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self._on_slider(self.worker.count_line_pct)

        # Hàng 5: đèn mô phỏng (trái) và số liệu (phải) trên cùng một hàng
        info = ctk.CTkFrame(self, fg_color="transparent")
        info.grid(row=5, column=0, columnspan=3, sticky="ew", padx=10, pady=(6, 10))
        info.grid_columnconfigure(1, weight=1)
        self.light = SignalLight(info)
        self.light.grid(row=0, column=0, padx=(0, 10))
        self.light_label = ctk.CTkLabel(info, text="", anchor="w", width=120,
                                        font=ctk.CTkFont(size=16, weight="bold"))
        self.light_label.grid(row=0, column=1, sticky="w")
        self.stats_label = ctk.CTkLabel(info, text="", anchor="e", justify="right")
        self.stats_label.grid(row=0, column=2, sticky="e")

    # ---------------- sự kiện ----------------
    def _on_video_resize(self, event):
        self.worker.set_display_size(event.width, event.height)

    def _on_pick_sample(self, name):
        if name.startswith("("):
            return
        self.entry.delete(0, "end")
        self.entry.insert(0, name)
        self.sample_menu.set(SAMPLE_PLACEHOLDER)     # tránh hiểu nhầm nguồn đang dùng

    def _on_slider(self, value):
        self.worker.set_count_line_pct(value)
        self.line_label.configure(text=f"Vạch đếm: {int(value)}% (0 = mép dưới)")

    def _toggle(self):
        if self.worker.is_active:
            self.worker.stop()
        else:
            source = self.entry.get().strip()
            if source:
                self.worker.start(source)

    # ---------------- cập nhật định kỳ ----------------
    def update_signal(self, color, seconds):
        self.light.set_state(color)
        self.light_label.configure(text=f"{COLOR_TEXT[color]}: {seconds}s")

    def refresh(self):
        st = self.worker.status

        if st.state == "running":
            text = f"Đang chạy · {st.fps:.0f} FPS"
            if st.lag >= 0.5:
                text += f" · trễ {st.lag:.1f}s (máy xử lý không kịp thời gian thực)"
            if st.message:
                text += f" · {st.message}"
        elif st.state == "error":
            text = f"Lỗi: {st.message}"
        else:
            text = STATE_TEXT.get(st.state, st.state)
        if self.worker.is_stopping:
            text = "Đang dừng..."
        self.status_label.configure(text=text)
        self.button.configure(
            text="Stop" if self.worker.is_active and not self.worker.is_stopping else "Start")

        if self.worker.frame_id != self._last_frame_id and self.worker.latest_frame is not None:
            self._last_frame_id = self.worker.frame_id
            self._photo = ImageTk.PhotoImage(Image.fromarray(self.worker.latest_frame))
            self.video_label.configure(image=self._photo, text="")

        bc = st.by_class or {}
        self.stats_label.configure(text=(
            f"Qua vạch: {st.total}  |  Xe máy {bc.get('motorbike', 0)}  Ô tô {bc.get('car', 0)}  "
            f"Bus {bc.get('bus', 0)}  Tải {bc.get('truck', 0)}\n"
            f"PCU/phút (TB {st.buckets_ready}/{config.WINDOW_BUCKETS} mốc): "
            f"{st.window_pcu_per_min:.1f}  |  Xe đang tiến ra: {st.active}"))
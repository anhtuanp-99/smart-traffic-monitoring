"""Luồng xử lý một camera: đọc video -> xử lý -> cập nhật số liệu cho giao diện."""
import threading
import time
import traceback
from dataclasses import dataclass, field

import cv2

from . import config
from .aggregator import Aggregator
from .counter import RouteCounter
from .processor import TrafficProcessor
from .video_source import (fit_to_box, is_file_source, open_video_capture,
                           resize_to_width, resolve_source)


@dataclass
class RouteStatus:
    state: str = "idle"          # idle | loading | running | stopped | error
    message: str = ""
    total: int = 0
    by_class: dict = field(default_factory=dict)
    pcu_total: float = 0.0
    window_pcu_per_min: float = 0.0
    buckets_ready: int = 0
    active: int = 0
    fps: float = 0.0


class CameraWorker:
    def __init__(self, route_id, on_bucket=None):
        self.route_id = route_id
        self.on_bucket = on_bucket      # gọi khi hết mỗi mốc: on_bucket(route_id, bucket)
        self.processor = None
        self.counter = RouteCounter()
        self.aggregator = Aggregator()
        self.status = RouteStatus()
        self.count_line_pct = float(config.ROUTES[route_id]["count_line_pct"])

        self.latest_frame = None     # ảnh RGB để giao diện hiển thị
        self.display_size = (config.PANEL_VIDEO_WIDTH, config.PANEL_VIDEO_HEIGHT)
        self.frame_id = 0
        self._thread = None
        self._stop = threading.Event()

    # ---------------- điều khiển ----------------
    @property
    def is_active(self):
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_stopping(self):
        return self.is_active and self._stop.is_set()

    def start(self, source_text):
        if self.is_active:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(source_text,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def join(self, timeout=3.0):
        if self._thread is not None:
            self._thread.join(timeout)

    def set_count_line_pct(self, pct):
        self.count_line_pct = float(pct)

    def set_display_size(self, width, height):
        """Giao diện báo kích thước khung video thật để luồng này resize ảnh cho vừa."""
        self.display_size = (max(160, int(width)), max(90, int(height)))

    # ---------------- luồng chính ----------------
    def _publish(self, state, message="", active=0, fps=0.0):
        self.status = RouteStatus(
            state=state, message=message,
            total=self.counter.total, by_class=dict(self.counter.by_class),
            pcu_total=round(self.counter.pcu_total, 1),
            window_pcu_per_min=round(self.aggregator.avg_pcu_per_min(), 1),
            buckets_ready=self.aggregator.buckets_ready,
            active=active, fps=round(fps, 1))

    def _publish_frame(self, frame):
        disp = fit_to_box(frame, *self.display_size)
        self.latest_frame = cv2.cvtColor(disp, cv2.COLOR_BGR2RGB)
        self.frame_id += 1

    def _emit_bucket(self, bucket):
        """Báo mốc vừa hoàn thành (ví dụ để ghi CSDL). Lỗi ở nơi nhận không làm dừng camera."""
        if self.on_bucket is None:
            return
        try:
            self.on_bucket(self.route_id, bucket)
        except Exception:
            traceback.print_exc()

    @staticmethod
    def _sync_playback(cap, frames_read, t0, fps):
        """Phát video file đúng tốc độ gốc: chạy nhanh thì chờ, xử lý chậm thì bỏ bớt frame."""
        target = (time.time() - t0) * fps
        if frames_read > target:
            time.sleep(min((frames_read - target) / fps, 0.1))
        else:
            for _ in range(min(int(target - frames_read), config.MAX_FRAME_SKIP)):
                if not cap.grab():
                    break
                frames_read += 1
        return frames_read

    def _run(self, source_text):
        cap = None
        try:
            self._publish("loading", "Đang nạp mô hình...")
            if self.processor is None:
                self.processor = TrafficProcessor(self.route_id)
            self.processor.reset()
            self.counter.reset()
            self.aggregator.reset()

            source = resolve_source(source_text)
            cap = open_video_capture(source)
            if not cap.isOpened():
                raise RuntimeError(f"Không mở được nguồn video: {source_text}")

            is_file = is_file_source(source)
            fps = cap.get(cv2.CAP_PROP_FPS) or 0
            if not 1 < fps < 240:
                fps = 30.0

            t0, frames_read = time.time(), 0
            looped_just_now = False
            fps_ema, last = 0.0, time.time()

            while not self._stop.is_set():
                if is_file:
                    frames_read = self._sync_playback(cap, frames_read, t0, fps)

                ok, frame = cap.read()
                if not ok:
                    if is_file and config.LOOP_VIDEO_FILES and not looped_just_now:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        self.processor.reset()
                        t0, frames_read, looped_just_now = time.time(), 0, True
                        continue
                    break
                looped_just_now = False
                frames_read += 1

                frame = resize_to_width(frame, config.PROCESS_WIDTH)
                self.processor.count_line_pct = self.count_line_pct
                annotated, counted = self.processor.process_frame(frame)

                now = time.time()
                for bucket in self.aggregator.tick(now):
                    self._emit_bucket(bucket)
                for name in counted:
                    self.counter.add(name)
                    self.aggregator.add_vehicle(
                        name, config.PCU_WEIGHTS.get(name, 1.0), now)

                dt = now - last
                last = now
                if dt > 0:
                    fps_ema = (0.9 * fps_ema + 0.1 / dt) if fps_ema else 1 / dt

                self._publish_frame(annotated)
                self._publish("running", active=self.processor.active_vehicles, fps=fps_ema)

            self._publish("stopped", "Đã dừng")
        except Exception as exc:                       # hiển thị lỗi lên giao diện
            traceback.print_exc()
            self._publish("error", str(exc))
        finally:
            if cap is not None:
                cap.release()
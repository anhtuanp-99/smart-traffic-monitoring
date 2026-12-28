"""Luồng xử lý một camera: đọc video -> xử lý -> cập nhật số liệu cho giao diện."""
import threading
import time
import traceback
from dataclasses import dataclass, field

import cv2

from . import config
from .aggregator import Aggregator
from .counter import RouteCounter
from .frame_sampler import FileFrameSampler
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
    lag: float = 0.0             # số giây xử lý đang trễ so với thời gian thực (video file)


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
    def _publish(self, state, message="", active=0, fps=0.0, lag=0.0):
        self.status = RouteStatus(
            state=state, message=message,
            total=self.counter.total, by_class=dict(self.counter.by_class),
            pcu_total=round(self.counter.pcu_total, 1),
            window_pcu_per_min=round(self.aggregator.avg_pcu_per_min(), 1),
            buckets_ready=self.aggregator.buckets_ready,
            active=active, fps=round(fps, 1), lag=round(lag, 2))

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
            sampler, info = None, ""
            if is_file:
                meta_fps = cap.get(cv2.CAP_PROP_FPS) or 0
                if not 1 < meta_fps < 240:
                    meta_fps = 30.0
                target_fps = getattr(config, "FILE_TARGET_FPS", 20)
                sampler = FileFrameSampler(cap, target_fps, fallback_fps=meta_fps)
                info = (f"video {int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}, "
                        f"{meta_fps:.0f} FPS gốc, lấy mẫu {target_fps} FPS")

            looped_just_now = False
            lag = 0.0
            fps_ema, last = 0.0, time.time()

            while not self._stop.is_set():
                if is_file:
                    ok, frame, lag = sampler.read(self._stop.is_set)
                else:
                    ok, frame = cap.read()
                if not ok:
                    if self._stop.is_set():
                        break
                    if is_file and config.LOOP_VIDEO_FILES and not looped_just_now:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        sampler.reset()
                        self.processor.reset()
                        looped_just_now = True
                        continue
                    break
                looped_just_now = False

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
                self._publish("running", info, active=self.processor.active_vehicles, fps=fps_ema, lag=lag)

            self._publish("stopped", "Đã dừng")
        except Exception as exc:                       # hiển thị lỗi lên giao diện
            traceback.print_exc()
            self._publish("error", str(exc))
        finally:
            if cap is not None:
                cap.release()
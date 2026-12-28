"""Lấy khung hình từ video FILE: phát theo thời gian thực và lấy mẫu về một tốc độ cố định.

Camera điện thoại chạy khoảng 20 FPS, còn video file thường 30 hoặc 60 FPS. Nếu xử lý mọi khung hình thì
máy không kịp (video bị chậm dần) và bộ bám vết nhận khoảng cách giữa các khung khác với khi dùng camera.
Bộ lấy mẫu này khắc phục bằng cách:
  1. Lấy mẫu đều theo THỜI GIAN về target_fps (ví dụ 20 FPS), bỏ qua các khung thừa (chỉ giải mã, không xử lý).
  2. Dùng mốc thời gian (PTS) của từng khung thay cho số FPS ghi trong file, nên đúng cả khi metadata FPS sai
     hoặc video có FPS thay đổi (VFR).
  3. Canh theo đồng hồ thật: nhanh thì chờ, xử lý không kịp thì bỏ bớt khung để bắt kịp, và báo độ trễ.
"""
import time

import cv2


class FileFrameSampler:
    MAX_WAIT = 1.0          # mốc thời gian nhảy xa hơn thế (giây) thì coi là bất thường, không chờ theo

    def __init__(self, cap, target_fps, fallback_fps=30.0, clock=time.time, sleep=time.sleep, max_skip=240):
        self.cap = cap
        self._interval = 1.0 / max(1.0, float(target_fps))
        self._fallback_dt = 1.0 / max(1.0, float(fallback_fps))
        self._max_skip = max_skip   # tối đa số khung bỏ qua cho một lần đọc (chặn tua nhanh khi mốc thời gian sai)
        self._clock = clock
        self._sleep = sleep
        self.reset()

    def reset(self):
        """Gọi khi bắt đầu phát lại từ đầu (sau khi cap.set(CAP_PROP_POS_FRAMES, 0))."""
        self._t0 = None             # mốc đồng hồ thật khi bắt đầu phát
        self._next_process = 0.0    # thời điểm video của mẫu kế tiếp trên lưới lấy mẫu đều
        self._last_t = -1.0         # mốc thời gian video của khung vừa giải mã (tính từ khung đầu tiên)
        self._origin = None         # mốc thời gian thô của khung đầu tiên (file có thể không bắt đầu từ 0)
        self._count = 0             # số khung đã giải mã kể từ lần reset

    # ------------------------------------------------------------------
    def _timestamp(self):
        """Mốc thời gian (giây) của khung vừa giải mã theo PTS; None nếu không có."""
        try:
            ms = float(self.cap.get(cv2.CAP_PROP_POS_MSEC))
        except Exception:
            return None
        return ms / 1000.0 if (ms > 0 or self._count == 1) else None

    def _grab(self):
        """Giải mã khung kế tiếp (chưa lấy ảnh). Trả về mốc thời gian video, None nếu hết video."""
        if not self.cap.grab():
            return None
        self._count += 1
        raw = self._timestamp()
        if self._count == 1:
            self._origin = raw if raw is not None else 0.0
        t = None if raw is None else raw - self._origin
        if t is None or t <= self._last_t:       # không có hoặc không tăng: ước lượng theo FPS dự phòng
            t = self._last_t + self._fallback_dt if self._last_t >= 0 else 0.0
        self._last_t = t
        return t

    def read(self, should_stop=None):
        """Trả về (ok, frame, lag). lag là số giây khung này đã trễ so với đồng hồ thật (0 nếu kịp)."""
        should_stop = should_stop or (lambda: False)
        if self._t0 is None:
            self._t0 = self._clock()

        now = self._clock() - self._t0
        target = max(self._next_process, now)    # xử lý chậm thì nhảy tới hiện tại, bỏ các khung đã quá hạn
        skipped = 0
        while True:
            if should_stop():
                return False, None, 0.0
            t = self._grab()
            if t is None:
                return False, None, 0.0          # hết video
            if t >= target - 1e-9 or skipped >= self._max_skip:
                break
            skipped += 1
        ok, frame = self.cap.retrieve()
        if not ok:
            return False, None, 0.0
        self._next_process = target + self._interval

        wait = t - (self._clock() - self._t0)
        if wait > self.MAX_WAIT:                 # mốc thời gian nhảy bất thường: canh lại đồng hồ, không đứng hình
            self._t0 -= wait - self._interval
        while True:                              # còn ở tương lai thì chờ cho khớp đồng hồ thật
            wait = t - (self._clock() - self._t0)
            if wait <= 0.001 or should_stop():           # dưới 1 ms coi như đã kịp
                break
            self._sleep(min(wait, 0.05))
        lag = max(0.0, (self._clock() - self._t0) - t)
        return True, frame, lag
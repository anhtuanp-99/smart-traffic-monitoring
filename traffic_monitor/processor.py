"""Lõi xử lý một camera: YOLO -> ByteTrack -> xác định hướng -> đếm xe đi ra xa qua vạch."""
from collections import defaultdict, deque

import numpy as np
from ultralytics import YOLO

from . import config, drawing


class TrafficProcessor:
    PRUNE_EVERY = 300      # dọn lịch sử mỗi 300 frame
    STALE_AFTER = 150      # xe vắng mặt > 150 frame thì xóa lịch sử

    def __init__(self, route_id):
        if not config.MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Không tìm thấy mô hình: {config.MODEL_PATH}\n"
                "-> Hãy đặt file best.pt vào thư mục weights/")

        self.route_id = route_id
        self.count_line_pct = config.ROUTES[route_id]["count_line_pct"]
        self.device = config.DEVICE
        self.half = bool(config.YOLO_HALF) and str(self.device) != "cpu"   # FP16 chỉ dùng được trên GPU

        # Mỗi camera cần 1 instance YOLO riêng vì tracker giữ trạng thái theo instance
        self.model = YOLO(str(config.MODEL_PATH))
        self.model.predict(np.zeros((640, 640, 3), dtype=np.uint8),
                           device=self.device, half=self.half, imgsz=config.YOLO_IMGSZ, verbose=False)
        self.reset()

    def reset(self):
        """Xóa trạng thái bám vết (gọi khi bắt đầu phiên mới hoặc khi video phát lại)."""
        self.track_history = defaultdict(lambda: deque(maxlen=config.TRAIL_LENGTH))
        self.directions = {}
        self.last_seen = {}
        self.counted_ids = set()
        self.frame_idx = 0
        self.active_vehicles = 0
        self._fresh_tracker = True

    # ------------------------------------------------------------------
    def process_frame(self, frame):
        """Trả về (khung hình đã vẽ, danh sách loại xe vừa được đếm trong frame này)."""
        self.frame_idx += 1
        height = frame.shape[0]
        line_y = int(height * (1 - self.count_line_pct / 100.0))

        results = self.model.track(
            frame, persist=not self._fresh_tracker, tracker=config.TRACKER_TYPE,
            conf=config.CONFIDENCE_THRESHOLD, device=self.device, half=self.half,
            imgsz=config.YOLO_IMGSZ, verbose=False)
        self._fresh_tracker = False

        drawing.draw_count_line(frame, line_y, self.count_line_pct)

        counted, active = [], 0
        boxes = results[0].boxes
        if boxes.id is not None:
            xywh = boxes.xywh.cpu().numpy()
            track_ids = boxes.id.int().cpu().tolist()
            class_ids = boxes.cls.int().cpu().tolist()

            for (cx, cy, w, h), tid, cid in zip(xywh, track_ids, class_ids):
                class_name = config.CLASS_NAMES.get(cid, "unknown")
                history = self.track_history[tid]
                history.append((int(cx), int(cy)))
                self.last_seen[tid] = self.frame_idx

                direction = self._update_direction(tid, history, height)
                drawing.draw_vehicle(frame, cx, cy, w, h, tid, class_name)
                drawing.draw_trail(frame, history, direction)

                if direction == config.DIR_AWAY:
                    active += 1
                if self._crossed_line(tid, direction, history, line_y):
                    counted.append(class_name)

        self.active_vehicles = active
        if self.frame_idx % self.PRUNE_EVERY == 0:
            self._prune_stale_tracks()

        drawing.draw_route_label(frame, self.route_id, active)
        return frame, counted

    # ------------------------------------------------------------------
    def _update_direction(self, tid, history, frame_h):
        """Hướng theo độ dời tổng của tâm xe; dịch nhỏ (xe dừng) thì giữ hướng cũ."""
        k = min(len(history), config.DIRECTION_WINDOW)
        if k >= 2:
            dy = history[-1][1] - history[-k][1]
            threshold = config.DIRECTION_MIN_MOVE_RATIO * frame_h
            if dy <= -threshold:
                self.directions[tid] = config.DIR_AWAY
            elif dy >= threshold:
                self.directions[tid] = config.DIR_TOWARD
        return self.directions.get(tid, config.DIR_UNKNOWN)

    def _crossed_line(self, tid, direction, history, line_y):
        """Chỉ đếm xe đi ra xa (tâm dịch lên) cắt vạch, mỗi ID đếm đúng 1 lần."""
        if direction != config.DIR_AWAY or tid in self.counted_ids or len(history) < 2:
            return False
        prev_y, curr_y = history[-2][1], history[-1][1]
        if prev_y > line_y >= curr_y:
            self.counted_ids.add(tid)
            return True
        return False

    def _prune_stale_tracks(self):
        stale = [t for t, f in self.last_seen.items()
                 if self.frame_idx - f > self.STALE_AFTER]
        for t in stale:
            self.track_history.pop(t, None)
            self.directions.pop(t, None)
            self.last_seen.pop(t, None)
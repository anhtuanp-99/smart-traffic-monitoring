"""Gom số xe thành các mốc BUCKET_SECONDS và tính lưu lượng trung bình trên cửa sổ trượt."""
from collections import deque

from . import config


class Aggregator:
    def __init__(self, bucket_seconds=None, window_buckets=None):
        self.bucket_seconds = bucket_seconds or config.BUCKET_SECONDS
        self.window_buckets = window_buckets or config.WINDOW_BUCKETS
        self.reset()

    def reset(self):
        self.completed = deque(maxlen=self.window_buckets)
        self._start = None
        self._current = self._new_bucket()

    @staticmethod
    def _new_bucket():
        return {"pcu": 0.0, "total": 0,
                "by_class": {n: 0 for n in config.CLASS_NAMES.values()}}

    def tick(self, now):
        """Đóng các mốc đã đủ thời gian. Trả về danh sách mốc vừa đóng."""
        closed = []
        if self._start is None:
            self._start = now
            return closed
        while now - self._start >= self.bucket_seconds:
            bucket = self._current
            bucket["start"] = self._start
            bucket["end"] = self._start + self.bucket_seconds
            self.completed.append(bucket)
            closed.append(bucket)
            self._current = self._new_bucket()
            self._start += self.bucket_seconds
        return closed

    def add_vehicle(self, class_name, pcu, now):
        self.tick(now)
        self._current["pcu"] += pcu
        self._current["total"] += 1
        if class_name in self._current["by_class"]:
            self._current["by_class"][class_name] += 1

    @property
    def buckets_ready(self):
        return len(self.completed)

    @property
    def is_ready(self):
        return len(self.completed) >= self.window_buckets

    def avg_pcu_per_min(self):
        """PCU/phút trung bình của các mốc đã hoàn thành trong cửa sổ."""
        if not self.completed:
            return 0.0
        minutes = len(self.completed) * self.bucket_seconds / 60.0
        return sum(b["pcu"] for b in self.completed) / minutes

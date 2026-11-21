"""Bộ đếm tích lũy của một cung đường: số xe theo loại và tổng PCU."""
from . import config


class RouteCounter:
    def __init__(self):
        self.reset()

    def reset(self):
        self.total = 0
        self.pcu_total = 0.0
        self.by_class = {name: 0 for name in config.CLASS_NAMES.values()}

    def add(self, class_name):
        self.total += 1
        self.pcu_total += config.PCU_WEIGHTS.get(class_name, 1.0)
        if class_name in self.by_class:
            self.by_class[class_name] += 1

    def snapshot(self):
        return {
            "total": self.total,
            "pcu_total": round(self.pcu_total, 1),
            "by_class": dict(self.by_class),
        }

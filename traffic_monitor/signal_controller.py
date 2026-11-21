"""Máy trạng thái đèn giao thông mô phỏng cho 2 cung đường (ngược pha)."""
import math
import time

from . import config

RED, YELLOW, GREEN = "red", "yellow", "green"


class SignalController:
    def __init__(self, green_1=None, green_2=None):
        self.green_1 = green_1 or config.GREEN_DEFAULT_1
        self.green_2 = green_2 or config.GREEN_DEFAULT_2
        y, ar, ex = config.YELLOW, config.ALL_RED, config.EXTRA_RED
        phases = [
            (GREEN, RED, self.green_1),
            (YELLOW, RED, y),
            (RED, RED, ar),
            (RED, GREEN, self.green_2),
            (RED, YELLOW, y),
            (RED, RED, ar),
            (RED, RED, ex),
        ]
        self.phases = [p for p in phases if p[2] > 0]
        self.cycle = sum(p[2] for p in self.phases)
        self._t0 = None

    def start(self, now=None):
        self._t0 = time.monotonic() if now is None else now

    def _color(self, phase_idx, route_id):
        return self.phases[phase_idx][route_id - 1]

    def get_display(self, route_id, now=None):
        """Trả về (màu hiện tại, số giây còn lại của màu đó) cho cung đường."""
        now = time.monotonic() if now is None else now
        if self._t0 is None:
            self._t0 = now
        t = (now - self._t0) % self.cycle

        acc, idx, elapsed = 0.0, 0, 0.0
        for i, phase in enumerate(self.phases):
            if t < acc + phase[2]:
                idx, elapsed = i, t - acc
                break
            acc += phase[2]

        color = self._color(idx, route_id)
        remaining = self.phases[idx][2] - elapsed

        # Màu đỏ kéo dài qua nhiều pha liên tiếp: cộng dồn đến khi đổi màu
        n = len(self.phases)
        j = (idx + 1) % n
        while j != idx and self._color(j, route_id) == color:
            remaining += self.phases[j][2]
            j = (j + 1) % n
        return color, int(math.ceil(remaining))

    def info(self):
        return {
            "green_seconds": {"route_1": self.green_1, "route_2": self.green_2},
            "yellow_seconds": config.YELLOW,
            "all_red_seconds": config.ALL_RED,
            "extra_red_seconds": config.EXTRA_RED,
            "cycle_seconds": self.cycle,
        }

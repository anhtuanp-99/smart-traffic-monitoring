"""Gợi ý điều chỉnh thời gian đèn xanh từ lưu lượng (PCU/phút) của 2 cung đường.

Hàm thuần, không phụ thuộc YOLO/UI nên dễ kiểm thử. Chỉ GỢI Ý, không tự áp dụng.
"""
from dataclasses import dataclass, asdict
from typing import Optional

from . import config


@dataclass
class Advice:
    ready: bool = False
    triggered: bool = False
    heavier_route: Optional[int] = None
    imbalance_pct: Optional[float] = None
    pcu_route_1: float = 0.0
    pcu_route_2: float = 0.0
    green_1: int = config.GREEN_DEFAULT_1
    green_2: int = config.GREEN_DEFAULT_2
    message: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def waiting(cls, message):
        return cls(ready=False, message=message)


def _clamp(value, low, high):
    return max(low, min(high, value))


def advise(p1, p2):
    """p1, p2: lưu lượng trung bình (PCU/phút) của cung 1 và cung 2."""
    base = {"pcu_route_1": round(p1, 1), "pcu_route_2": round(p2, 1)}
    total = p1 + p2

    if total < config.MIN_TOTAL_PCU_PER_MIN:
        return Advice(ready=True, message=(
            f"Lưu lượng thấp (dưới {config.MIN_TOTAL_PCU_PER_MIN} PCU/phút), "
            "giữ nguyên bộ đèn mặc định."), **base)

    heavier = 1 if p1 >= p2 else 2
    lighter = 2 if heavier == 1 else 1
    hi, lo = max(p1, p2), min(p1, p2)
    imbalance = (hi / lo - 1) * 100 if lo > 0 else float("inf")
    shown = min(imbalance, 999.0)

    if imbalance < config.IMBALANCE_TRIGGER_PCT:
        return Advice(ready=True, imbalance_pct=round(shown, 1), message=(
            f"Hai cung đường cân bằng (chênh {shown:.0f}% < {config.IMBALANCE_TRIGGER_PCT}%), "
            "giữ nguyên bộ đèn mặc định."), **base)

    # Giữ nguyên tổng thời gian xanh, chia theo tỉ lệ lưu lượng, có chặn min/max
    g_total = config.GREEN_DEFAULT_1 + config.GREEN_DEFAULT_2
    low = max(config.MIN_GREEN, g_total - config.MAX_GREEN)
    high = min(config.MAX_GREEN, g_total - config.MIN_GREEN)
    if low > high:
        low = high = g_total // 2
    g_heavy = int(_clamp(round(g_total * hi / total), low, high))
    g_light = g_total - g_heavy

    greens = {heavier: g_heavy, lighter: g_light}
    return Advice(
        ready=True, triggered=True, heavier_route=heavier,
        imbalance_pct=round(shown, 1),
        green_1=greens[1], green_2=greens[2],
        message=(f"Cung {heavier} đông hơn {shown:.0f}% → đề xuất tăng đèn xanh "
                 f"Cung {heavier} lên {g_heavy}s, Cung {lighter} còn {g_light}s."),
        **base)

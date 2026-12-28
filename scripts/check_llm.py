"""Kiểm tra khóa LLM trong file .env:  python scripts/check_llm.py

Gửi một câu hỏi mẫu kèm số liệu mẫu (cung 1: 60 PCU/phút, cung 2: 30 PCU/phút) và in câu trả lời.
Không in khóa API."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from traffic_monitor import config                                   # noqa: E402  (nạp .env)
from traffic_monitor.llm_service import ChatError, ChatService      # noqa: E402
from traffic_monitor.signal_advisor import advise                    # noqa: E402

QUESTION = "Cung nào đang đông hơn, vì sao, và nên chỉnh đèn thế nào?"


def sample_snapshot():
    a = advise(60, 30)
    by = {"motorbike": 40, "car": 5, "bus": 1, "truck": 2}
    return {
        "window_buckets": config.WINDOW_BUCKETS, "bucket_seconds": config.BUCKET_SECONDS,
        "routes": {
            1: {"name": "Cung đường 1", "state": "running", "pcu_per_min": 60.0,
                "buckets_ready": config.WINDOW_BUCKETS, "total": 48, "by_class": by, "active": 6},
            2: {"name": "Cung đường 2", "state": "running", "pcu_per_min": 30.0,
                "buckets_ready": config.WINDOW_BUCKETS, "total": 25, "by_class": by, "active": 3}},
        "advice": {"ready": True, "triggered": a.triggered, "heavier_route": a.heavier_route,
                   "imbalance_pct": a.imbalance_pct, "pcu_route_1": a.pcu_route_1,
                   "pcu_route_2": a.pcu_route_2, "green_1": a.green_1, "green_2": a.green_2},
        "lights": {"green_1": config.GREEN_DEFAULT_1, "green_2": config.GREEN_DEFAULT_2,
                   "yellow": config.YELLOW, "all_red": config.ALL_RED,
                   "cycle": 2 * (config.GREEN_DEFAULT_1 + config.YELLOW + config.ALL_RED)},
        "thresholds": {"imbalance_pct": config.IMBALANCE_TRIGGER_PCT,
                       "min_total_pcu": config.MIN_TOTAL_PCU_PER_MIN},
    }


def main():
    service = ChatService()
    if not service.enabled:
        print("Chưa có LLM_API_KEY. Sao chép .env.example thành .env rồi điền khóa vào.")
        return 1
    print(f"API: {service.base_url}\nModel: {service.model}\nCâu hỏi mẫu: {QUESTION}\nĐang gọi thử...")
    try:
        reply = service.ask_sync(QUESTION, sample_snapshot())
    except ChatError as exc:
        print(f"\nThất bại: {exc}")
        return 2
    print(f"\nOK. Trợ lý AI trả lời:\n{reply}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
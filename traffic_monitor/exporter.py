"""Xuất báo cáo JSON (lưu trong logs/)."""
import json
from dataclasses import asdict
from datetime import datetime

from . import config


def export_json_log(statuses, advice, signal_info):
    """statuses: {route_id: RouteStatus}. Ghi 1 file JSON và trả về đường dẫn."""
    now = datetime.now()
    day_dir = config.LOG_DIR / f"{now:%Y-%m-%d}"          # mỗi ngày một thư mục
    day_dir.mkdir(parents=True, exist_ok=True)

    routes = {}
    for route_id, st in statuses.items():
        data = asdict(st)
        routes[f"route_{route_id}"] = {
            "state": data["state"],
            "total_vehicles": data["total"],
            "breakdown": data["by_class"],
            "pcu_total": data["pcu_total"],
            "window_pcu_per_min": data["window_pcu_per_min"],
            "window_buckets_ready": data["buckets_ready"],
            "active_vehicles_moving_away": data["active"],
        }

    log_data = {
        "timestamp": now.isoformat(),
        "location": config.LOCATION_NAME,
        "interval_seconds": config.EXPORT_INTERVAL_SECONDS,
        "window": {"bucket_seconds": config.BUCKET_SECONDS,
                   "buckets": config.WINDOW_BUCKETS},
        "routes": routes,
        "signal_default": signal_info,
        "advice": advice.to_dict(),
    }

    filepath = day_dir / f"traffic_log_{now:%H-%M-%S}.json"
    suffix = 1
    while filepath.exists():                              # hai lần xuất trong cùng một giây
        filepath = day_dir / f"traffic_log_{now:%H-%M-%S}_{suffix}.json"
        suffix += 1
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(log_data, f, ensure_ascii=False, indent=4)
    print(f"[LOG] Đã xuất báo cáo JSON tại: {filepath}")
    return filepath
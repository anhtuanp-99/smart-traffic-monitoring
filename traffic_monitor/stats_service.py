"""Truy vấn thống kê từ CSDL cho tab Thống kê. PCU được tính khi truy vấn: quantity x pcu_weight."""
from . import config
from .db.database import session


def available_dates(db_path=None):
    with session(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT date(recorded_at) AS d FROM traffic_stats ORDER BY d DESC").fetchall()
    return [r["d"] for r in rows]


def summary(date=None, db_path=None):
    """{route_id: {'name', 'by_type': {loại xe: số xe}, 'vehicles', 'pcu'}} (date=None: tất cả các ngày)."""
    with session(db_path) as conn:
        routes = {r["route_id"]: r["name"] for r in conn.execute("SELECT route_id, name FROM routes")}
        rows = conn.execute(
            "SELECT s.route_id, v.name AS type_name, SUM(s.quantity) AS qty, "
            "       SUM(s.quantity * v.pcu_weight) AS pcu "
            "FROM traffic_stats s JOIN vehicle_types v ON v.type_id = s.type_id "
            "WHERE (? IS NULL OR date(s.recorded_at) = ?) "
            "GROUP BY s.route_id, v.name", (date, date)).fetchall()
    result = {rid: {"name": name, "by_type": {t: 0 for t in config.CLASS_NAMES.values()},
                    "vehicles": 0, "pcu": 0.0} for rid, name in routes.items()}
    for r in rows:
        entry = result[r["route_id"]]
        entry["by_type"][r["type_name"]] = r["qty"]
        entry["vehicles"] += r["qty"]
        entry["pcu"] += r["pcu"]
    return result


def hourly(date=None, db_path=None):
    """{route_id: {'vehicles': [24 giá trị], 'pcu': [24 giá trị]}} theo giờ trong ngày."""
    with session(db_path) as conn:
        route_ids = [r["route_id"] for r in conn.execute("SELECT route_id FROM routes")]
        rows = conn.execute(
            "SELECT CAST(strftime('%H', s.recorded_at) AS INTEGER) AS hour, s.route_id, "
            "       SUM(s.quantity) AS vehicles, SUM(s.quantity * v.pcu_weight) AS pcu "
            "FROM traffic_stats s JOIN vehicle_types v ON v.type_id = s.type_id "
            "WHERE (? IS NULL OR date(s.recorded_at) = ?) "
            "GROUP BY hour, s.route_id", (date, date)).fetchall()
    result = {rid: {"vehicles": [0] * 24, "pcu": [0.0] * 24} for rid in route_ids}
    for r in rows:
        result[r["route_id"]]["vehicles"][r["hour"]] = r["vehicles"]
        result[r["route_id"]]["pcu"][r["hour"]] = r["pcu"]
    return result


def recent_suggestions(limit=20, db_path=None):
    with session(db_path) as conn:
        rows = conn.execute(
            "SELECT recorded_at, heavier_route_id, imbalance_pct, green_1, green_2, content, source "
            "FROM signal_suggestions ORDER BY suggestion_id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]

"""Kết nối SQLite, tạo bảng (có khóa chính, khóa ngoại, ràng buộc) và dữ liệu danh mục."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .. import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('admin', 'user')),
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS routes (
    route_id INTEGER PRIMARY KEY,
    name     TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS vehicle_types (
    type_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    pcu_weight REAL NOT NULL CHECK (pcu_weight > 0)
);

CREATE TABLE IF NOT EXISTS traffic_stats (
    stat_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    route_id    INTEGER NOT NULL REFERENCES routes (route_id),
    type_id     INTEGER NOT NULL REFERENCES vehicle_types (type_id),
    recorded_at TEXT    NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity >= 0),
    UNIQUE (route_id, type_id, recorded_at)
);

CREATE TABLE IF NOT EXISTS signal_suggestions (
    suggestion_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    heavier_route_id INTEGER REFERENCES routes (route_id),
    recorded_at      TEXT    NOT NULL,
    imbalance_pct    REAL,
    green_1          INTEGER NOT NULL,
    green_2          INTEGER NOT NULL,
    content          TEXT    NOT NULL,
    source           TEXT    NOT NULL CHECK (source IN ('llm', 'rule'))
);

CREATE INDEX IF NOT EXISTS idx_stats_time ON traffic_stats (recorded_at);
"""


def connect(db_path=None):
    """Mở một kết nối mới (mỗi luồng dùng kết nối riêng). Bật khóa ngoại và chế độ WAL."""
    path = Path(db_path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")     # SQLite mặc định KHÔNG kiểm tra khóa ngoại
    conn.execute("PRAGMA journal_mode = WAL")    # đọc không chặn ghi
    return conn


@contextmanager
def session(db_path=None):
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=None):
    """Tạo bảng nếu chưa có và đồng bộ bảng danh mục (cung đường, loại xe + hệ số PCU) từ config."""
    with session(db_path) as conn:
        conn.executescript(SCHEMA)
        for route_id, cfg in config.ROUTES.items():
            conn.execute(
                "INSERT INTO routes (route_id, name) VALUES (?, ?) "
                "ON CONFLICT (route_id) DO UPDATE SET name = excluded.name",
                (route_id, cfg["name"]))
        for name in config.CLASS_NAMES.values():
            conn.execute(
                "INSERT INTO vehicle_types (name, pcu_weight) VALUES (?, ?) "
                "ON CONFLICT (name) DO UPDATE SET pcu_weight = excluded.pcu_weight",
                (name, config.PCU_WEIGHTS.get(name, 1.0)))

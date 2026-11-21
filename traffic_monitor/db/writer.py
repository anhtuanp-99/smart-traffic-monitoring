"""Luồng ghi CSDL: các luồng camera chỉ đưa dữ liệu vào hàng đợi, một luồng riêng ghi vào SQLite
(tránh tranh chấp khóa file và không làm chậm xử lý hình)."""
import queue
import threading
import traceback
from datetime import datetime

from . import database

TIME_FMT = "%Y-%m-%d %H:%M:%S"


class StatsWriter:
    def __init__(self, db_path=None):
        self.db_path = db_path
        self._queue = queue.Queue()
        self._thread = None
        self.errors = 0

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def submit_bucket(self, route_id, bucket):
        """bucket: mốc từ Aggregator ({'by_class': {...}, 'end': epoch, ...})."""
        self._queue.put(("bucket", route_id, bucket))

    def submit_advice(self, advice):
        self._queue.put(("advice", advice))

    def stop(self, timeout=5.0):
        """Ghi nốt dữ liệu còn trong hàng đợi rồi dừng."""
        if self._thread is None:
            return
        self._queue.put(None)
        self._thread.join(timeout)
        self._thread = None

    # ------------------------------------------------------------------
    def _run(self):
        while True:
            item = self._queue.get()
            if item is None:
                break
            try:
                self._handle(item)
            except Exception:
                self.errors += 1
                traceback.print_exc()

    def _handle(self, item):
        with database.session(self.db_path) as conn:
            if item[0] == "bucket":
                _, route_id, bucket = item
                recorded_at = datetime.fromtimestamp(bucket["end"]).strftime(TIME_FMT)
                types = {r["name"]: r["type_id"]
                         for r in conn.execute("SELECT type_id, name FROM vehicle_types")}
                for name, quantity in bucket["by_class"].items():
                    if name in types:
                        conn.execute(
                            "INSERT OR IGNORE INTO traffic_stats "
                            "(route_id, type_id, recorded_at, quantity) VALUES (?, ?, ?, ?)",
                            (route_id, types[name], recorded_at, int(quantity)))
            elif item[0] == "advice":
                a = item[1]
                conn.execute(
                    "INSERT INTO signal_suggestions "
                    "(heavier_route_id, recorded_at, imbalance_pct, green_1, green_2, content, source) "
                    "VALUES (?, ?, ?, ?, ?, ?, 'rule')",
                    (a.heavier_route, datetime.now().strftime(TIME_FMT),
                     a.imbalance_pct, a.green_1, a.green_2, a.message))

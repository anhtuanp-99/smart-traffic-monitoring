"""Kiểm thử CSDL, đăng nhập, thống kê và luồng ghi:  python -m unittest tests.test_db_auth -v"""
import os
import sqlite3
import tempfile
import time
import unittest

from traffic_monitor import config, stats_service
from traffic_monitor.auth import AuthError, AuthService, hash_password, verify_password
from traffic_monitor.db import database
from traffic_monitor.db.writer import StatsWriter
from traffic_monitor.signal_advisor import advise


class DbTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "test.db")
        database.init_db(self.db)
        self.auth = AuthService(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def count(self, table):
        with database.session(self.db) as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class SchemaTest(DbTestCase):
    def test_seed_data(self):
        self.assertEqual(self.count("routes"), len(config.ROUTES))
        self.assertEqual(self.count("vehicle_types"), len(config.CLASS_NAMES))
        with database.session(self.db) as conn:
            w = conn.execute("SELECT pcu_weight FROM vehicle_types WHERE name='car'").fetchone()[0]
        self.assertEqual(w, config.PCU_WEIGHTS["car"])

    def test_init_is_idempotent(self):
        database.init_db(self.db)
        self.assertEqual(self.count("routes"), len(config.ROUTES))

    def test_foreign_key_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with database.session(self.db) as conn:
                conn.execute("INSERT INTO traffic_stats (route_id, type_id, recorded_at, quantity) "
                             "VALUES (999, 1, '2026-11-10 10:00:00', 1)")

    def test_unique_and_check_constraints(self):
        with database.session(self.db) as conn:
            conn.execute("INSERT INTO traffic_stats (route_id, type_id, recorded_at, quantity) "
                         "VALUES (1, 1, '2026-11-10 10:00:00', 3)")
        with self.assertRaises(sqlite3.IntegrityError):
            with database.session(self.db) as conn:
                conn.execute("INSERT INTO traffic_stats (route_id, type_id, recorded_at, quantity) "
                             "VALUES (1, 1, '2026-11-10 10:00:00', 4)")
        with self.assertRaises(sqlite3.IntegrityError):
            with database.session(self.db) as conn:
                conn.execute("INSERT INTO traffic_stats (route_id, type_id, recorded_at, quantity) "
                             "VALUES (1, 1, '2026-11-10 10:01:00', -1)")

    def test_role_check(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with database.session(self.db) as conn:
                conn.execute("INSERT INTO users (username, password_hash, role) VALUES ('x', 'y', 'boss')")


class AuthTest(DbTestCase):
    def test_password_hash(self):
        stored = hash_password("matkhau1", iterations=1000)
        self.assertTrue(verify_password("matkhau1", stored))
        self.assertFalse(verify_password("sai", stored))
        self.assertNotEqual(stored, hash_password("matkhau1", iterations=1000))   # salt ngẫu nhiên
        self.assertFalse(verify_password("x", "khong-phai-hash"))

    def test_first_admin_flow(self):
        self.assertFalse(self.auth.has_users())
        admin = self.auth.register_first_admin("admin", "matkhau1")
        self.assertEqual(admin["role"], "admin")
        self.assertTrue(self.auth.has_users())
        with self.assertRaises(AuthError):
            self.auth.register_first_admin("admin2", "matkhau1")

    def test_login(self):
        self.auth.register_first_admin("admin", "matkhau1")
        self.assertEqual(self.auth.login("admin", "matkhau1")["username"], "admin")
        with self.assertRaises(AuthError):
            self.auth.login("admin", "saimk")
        with self.assertRaises(AuthError):
            self.auth.login("khong_co", "matkhau1")

    def test_validation(self):
        with self.assertRaises(AuthError):
            self.auth.register_first_admin("ab", "matkhau1")          # tên quá ngắn
        with self.assertRaises(AuthError):
            self.auth.register_first_admin("có dấu", "matkhau1")      # ký tự không hợp lệ
        with self.assertRaises(AuthError):
            self.auth.register_first_admin("admin", "123")            # mật khẩu quá ngắn

    def test_permissions_and_user_management(self):
        admin = self.auth.register_first_admin("admin", "matkhau1")
        user = self.auth.create_user(admin, "nhanvien", "matkhau2")
        self.assertEqual(user["role"], "user")
        with self.assertRaises(AuthError):                            # User không được thêm tài khoản
            self.auth.create_user(user, "khac", "matkhau3")
        with self.assertRaises(AuthError):                            # trùng tên
            self.auth.create_user(admin, "nhanvien", "matkhau3")
        self.auth.set_active(admin, user["user_id"], False)
        with self.assertRaises(AuthError):                            # tài khoản bị khóa
            self.auth.login("nhanvien", "matkhau2")
        self.auth.set_active(admin, user["user_id"], True)
        self.assertEqual(self.auth.login("nhanvien", "matkhau2")["role"], "user")
        with self.assertRaises(AuthError):                            # không tự khóa / xóa mình
            self.auth.set_active(admin, admin["user_id"], False)
        with self.assertRaises(AuthError):
            self.auth.delete_user(admin, admin["user_id"])
        self.auth.delete_user(admin, user["user_id"])
        self.assertEqual(len(self.auth.list_users()), 1)


class WriterAndStatsTest(DbTestCase):
    def _bucket(self, end, **counts):
        by = {n: 0 for n in config.CLASS_NAMES.values()}
        by.update(counts)
        return {"by_class": by, "end": end}

    def test_writer_and_queries(self):
        writer = StatsWriter(self.db)
        writer.start()
        t = time.mktime((2026, 11, 10, 14, 30, 0, 0, 0, -1))
        writer.submit_bucket(1, self._bucket(t, motorbike=10, car=2))
        writer.submit_bucket(2, self._bucket(t, motorbike=4, bus=1))
        writer.submit_bucket(1, self._bucket(t + 3600, motorbike=6))
        writer.submit_bucket(1, self._bucket(t, motorbike=99))        # trùng mốc: bị bỏ qua
        writer.submit_advice(advise(60, 30))
        writer.stop()
        self.assertEqual(writer.errors, 0)

        self.assertEqual(self.count("traffic_stats"), 3 * len(config.CLASS_NAMES))
        self.assertEqual(self.count("signal_suggestions"), 1)

        self.assertEqual(stats_service.available_dates(self.db), ["2026-11-10"])
        s = stats_service.summary("2026-11-10", self.db)
        self.assertEqual(s[1]["by_type"]["motorbike"], 16)
        self.assertEqual(s[1]["vehicles"], 18)
        self.assertAlmostEqual(s[1]["pcu"], 16 * 1.0 + 2 * config.PCU_WEIGHTS["car"])
        self.assertAlmostEqual(s[2]["pcu"], 4 * 1.0 + 1 * config.PCU_WEIGHTS["bus"])
        self.assertEqual(stats_service.summary("2020-01-01", self.db)[1]["vehicles"], 0)

        h = stats_service.hourly("2026-11-10", self.db)
        self.assertAlmostEqual(h[1]["pcu"][14], 10 + 2 * config.PCU_WEIGHTS["car"])
        self.assertAlmostEqual(h[1]["pcu"][15], 6.0)
        self.assertEqual(len(h[2]["pcu"]), 24)

        sug = stats_service.recent_suggestions(5, self.db)
        self.assertEqual(sug[0]["green_1"], 45)
        self.assertEqual(sug[0]["heavier_route_id"], 1)


if __name__ == "__main__":
    unittest.main()

"""Tài khoản và đăng nhập: băm mật khẩu PBKDF2-HMAC-SHA256 (có salt), phân quyền admin / user."""
import hashlib
import hmac
import os
import re
import sqlite3

from . import config
from .db.database import session

ALGO = "pbkdf2_sha256"
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class AuthError(Exception):
    """Lỗi nghiệp vụ, thông báo bằng tiếng Việt để hiển thị trực tiếp lên giao diện."""


def hash_password(password, iterations=None, salt=None):
    iterations = iterations or config.PBKDF2_ITERATIONS
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{ALGO}${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        algo, iterations, salt_hex, hash_hex = stored.split("$")
        if algo != ALGO:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     bytes.fromhex(salt_hex), int(iterations))
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(digest.hex(), hash_hex)


class AuthService:
    def __init__(self, db_path=None):
        self.db_path = db_path

    # ---------------- tiện ích ----------------
    @staticmethod
    def _public(row):
        return {"user_id": row["user_id"], "username": row["username"], "role": row["role"],
                "is_active": bool(row["is_active"]), "created_at": row["created_at"]}

    @staticmethod
    def _validate(username, password):
        if not (config.MIN_USERNAME_LENGTH <= len(username) <= config.MAX_USERNAME_LENGTH):
            raise AuthError(f"Tên đăng nhập dài {config.MIN_USERNAME_LENGTH}-{config.MAX_USERNAME_LENGTH} ký tự.")
        if not USERNAME_RE.match(username):
            raise AuthError("Tên đăng nhập chỉ gồm chữ không dấu, số, gạch dưới, gạch ngang, dấu chấm.")
        if len(password) < config.MIN_PASSWORD_LENGTH:
            raise AuthError(f"Mật khẩu tối thiểu {config.MIN_PASSWORD_LENGTH} ký tự.")

    @staticmethod
    def _require_admin(actor):
        if not actor or actor.get("role") != "admin":
            raise AuthError("Chỉ Admin mới có quyền thực hiện thao tác này.")

    def _insert(self, conn, username, password, role):
        try:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                (username, hash_password(password), role))
        except sqlite3.IntegrityError:
            raise AuthError("Tên đăng nhập đã tồn tại.")
        return self._public(conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (cur.lastrowid,)).fetchone())

    # ---------------- chức năng ----------------
    def has_users(self):
        with session(self.db_path) as conn:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0

    def register_first_admin(self, username, password):
        """Chỉ dùng được khi CSDL chưa có tài khoản nào (lần chạy đầu tiên)."""
        username = username.strip()
        self._validate(username, password)
        with session(self.db_path) as conn:
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
                raise AuthError("Đã có tài khoản, không thể tạo Admin đầu tiên.")
            return self._insert(conn, username, password, "admin")

    def login(self, username, password):
        username = username.strip()
        with session(self.db_path) as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            raise AuthError("Sai tên đăng nhập hoặc mật khẩu.")
        if not row["is_active"]:
            raise AuthError("Tài khoản đã bị khóa.")
        return self._public(row)

    def create_user(self, actor, username, password, role="user"):
        self._require_admin(actor)
        if role not in ("admin", "user"):
            raise AuthError("Vai trò không hợp lệ.")
        username = username.strip()
        self._validate(username, password)
        with session(self.db_path) as conn:
            return self._insert(conn, username, password, role)

    def list_users(self):
        with session(self.db_path) as conn:
            return [self._public(r) for r in conn.execute("SELECT * FROM users ORDER BY user_id")]

    def set_active(self, actor, user_id, active):
        self._require_admin(actor)
        if user_id == actor["user_id"]:
            raise AuthError("Không thể khóa chính mình.")
        with session(self.db_path) as conn:
            cur = conn.execute("UPDATE users SET is_active = ? WHERE user_id = ?",
                               (1 if active else 0, user_id))
            if cur.rowcount == 0:
                raise AuthError("Không tìm thấy tài khoản.")

    def delete_user(self, actor, user_id):
        self._require_admin(actor)
        if user_id == actor["user_id"]:
            raise AuthError("Không thể xóa chính mình.")
        with session(self.db_path) as conn:
            cur = conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
            if cur.rowcount == 0:
                raise AuthError("Không tìm thấy tài khoản.")

"""Cửa sổ chính: đăng nhập -> giao diện có các tab Giám sát, Thống kê, Trợ lý AI, (Quản trị cho Admin)."""
import customtkinter as ctk

from .. import config
from ..auth import AuthService
from ..db.writer import StatsWriter
from .admin_tab import AdminTab
from .chat_tab import ChatTab
from .login_frame import LoginFrame
from .monitor_tab import MonitorTab
from .stats_tab import StatsTab

ROLE_TEXT = {"admin": "Admin", "user": "User"}
TAB_MONITOR, TAB_STATS, TAB_AI, TAB_ADMIN = "Giám sát", "Thống kê", "Trợ lý AI", "Quản trị"


class MainView(ctk.CTkFrame):
    def __init__(self, master, user, auth, writer, on_logout):
        super().__init__(master, fg_color="transparent")
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=10, pady=(8, 0))
        ctk.CTkLabel(bar, text=f"Xin chào, {user['username']} ({ROLE_TEXT.get(user['role'], '')})",
                     font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        ctk.CTkButton(bar, text="Đăng xuất", width=90, command=on_logout).pack(side="right")

        self.tabs = ctk.CTkTabview(self, command=self._on_tab)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=6)

        self.monitor = MonitorTab(self.tabs.add(TAB_MONITOR), writer, on_ask_ai=self._ask_ai)
        self.monitor.pack(fill="both", expand=True)
        self.stats = StatsTab(self.tabs.add(TAB_STATS))
        self.stats.pack(fill="both", expand=True)
        self.chat = ChatTab(self.tabs.add(TAB_AI), self.monitor.context_snapshot)
        self.chat.pack(fill="both", expand=True)
        if user["role"] == "admin":
            AdminTab(self.tabs.add(TAB_ADMIN), auth, user).pack(fill="both", expand=True)

    def _on_tab(self):
        if self.tabs.get() == TAB_STATS:
            self.stats.refresh()

    def _ask_ai(self, question):
        """Nút Hỏi AI ở tab Giám sát: chuyển sang tab Trợ lý AI và gửi câu hỏi."""
        self.tabs.set(TAB_AI)
        self.chat.send(question)

    def shutdown(self):
        self.monitor.shutdown()
        self.chat.shutdown()


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode(config.APPEARANCE_MODE)
        ctk.set_default_color_theme("blue")
        self.title(config.WINDOW_TITLE)
        self.auth = AuthService()
        self.writer = None
        self.main_view = None
        self.login_frame = None
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._show_login()

    def _clear(self):
        for widget in self.winfo_children():
            widget.destroy()

    def _shutdown_session(self):
        if self.main_view is not None:
            self.main_view.shutdown()
            self.main_view = None
        if self.writer is not None:
            self.writer.stop()
            self.writer = None

    def _set_zoomed(self, zoomed):
        try:
            self.state("zoomed" if zoomed else "normal")
        except Exception:        # hệ điều hành không hỗ trợ chế độ toàn màn hình
            pass

    def _show_login(self):
        self._shutdown_session()
        self._clear()
        self._set_zoomed(False)
        self.minsize(460, 560)
        self.geometry("460x560")
        self.login_frame = LoginFrame(self, self.auth, self._on_login)
        self.login_frame.pack(expand=True, padx=20, pady=20)

    def _on_login(self, user):
        self._clear()
        self.login_frame = None
        self.minsize(1000, 640)
        self.geometry("1280x820")
        if config.START_MAXIMIZED:
            self.after(60, lambda: self._set_zoomed(True))
        if config.DB_WRITE_STATS:
            self.writer = StatsWriter()
            self.writer.start()
        self.main_view = MainView(self, user, self.auth, self.writer, self._show_login)
        self.main_view.pack(fill="both", expand=True)

    def _on_close(self):
        self._shutdown_session()
        self.destroy()
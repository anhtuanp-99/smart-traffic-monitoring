"""Màn hình đăng nhập; lần chạy đầu tiên (chưa có tài khoản) chuyển thành tạo Admin."""
import customtkinter as ctk

from ..auth import AuthError


class LoginFrame(ctk.CTkFrame):
    def __init__(self, master, auth, on_success):
        super().__init__(master)
        self.auth = auth
        self.on_success = on_success
        self.first_run = not auth.has_users()

        ctk.CTkLabel(self, text="GIÁM SÁT GIAO THÔNG",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(30, 4))
        ctk.CTkLabel(self, text="Tạo tài khoản Admin đầu tiên" if self.first_run else "Đăng nhập",
                     font=ctk.CTkFont(size=16)).pack(pady=(0, 18))

        self.user_entry = ctk.CTkEntry(self, placeholder_text="Tên đăng nhập", width=280)
        self.user_entry.pack(pady=6, padx=30)
        self.pass_entry = ctk.CTkEntry(self, placeholder_text="Mật khẩu", show="*", width=280)
        self.pass_entry.pack(pady=6, padx=30)
        self.confirm_entry = None
        if self.first_run:
            self.confirm_entry = ctk.CTkEntry(self, placeholder_text="Nhập lại mật khẩu",
                                              show="*", width=280)
            self.confirm_entry.pack(pady=6, padx=30)

        self.message = ctk.CTkLabel(self, text="", text_color=("#d32f2f", "#ff6b6b"), wraplength=280)
        self.message.pack(pady=(8, 0))
        self.button = ctk.CTkButton(self, text="Tạo tài khoản" if self.first_run else "Đăng nhập",
                                    width=280, command=self._submit)
        self.button.pack(pady=(10, 30), padx=30)

        for entry in (self.user_entry, self.pass_entry, self.confirm_entry):
            if entry is not None:
                entry.bind("<Return>", lambda _event: self._submit())

    def _submit(self):
        username = self.user_entry.get().strip()
        password = self.pass_entry.get()
        try:
            if self.first_run:
                if password != self.confirm_entry.get():
                    raise AuthError("Hai mật khẩu không khớp.")
                user = self.auth.register_first_admin(username, password)
            else:
                user = self.auth.login(username, password)
        except AuthError as exc:
            self.message.configure(text=str(exc))
            return
        self.on_success(user)
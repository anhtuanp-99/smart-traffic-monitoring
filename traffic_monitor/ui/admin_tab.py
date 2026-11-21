"""Tab Quản trị (chỉ Admin): thêm, khóa/mở khóa, xóa tài khoản."""
import customtkinter as ctk

from ..auth import AuthError

ROLE_TEXT = {"admin": "Admin", "user": "User"}


class AdminTab(ctk.CTkFrame):
    def __init__(self, master, auth, actor):
        super().__init__(master, fg_color="transparent")
        self.auth = auth
        self.actor = actor

        form = ctk.CTkFrame(self)
        form.pack(fill="x", padx=10, pady=(10, 4))
        ctk.CTkLabel(form, text="Thêm tài khoản", font=ctk.CTkFont(weight="bold")
                     ).grid(row=0, column=0, columnspan=5, sticky="w", padx=10, pady=(8, 2))
        self.username = ctk.CTkEntry(form, placeholder_text="Tên đăng nhập", width=200)
        self.username.grid(row=1, column=0, padx=10, pady=8)
        self.password = ctk.CTkEntry(form, placeholder_text="Mật khẩu", show="*", width=200)
        self.password.grid(row=1, column=1, padx=6, pady=8)
        self.role_menu = ctk.CTkOptionMenu(form, values=["user", "admin"], width=100)
        self.role_menu.set("user")
        self.role_menu.grid(row=1, column=2, padx=6, pady=8)
        ctk.CTkButton(form, text="Thêm", width=90, command=self._add).grid(row=1, column=3, padx=6)
        self.message = ctk.CTkLabel(form, text="", anchor="w")
        self.message.grid(row=2, column=0, columnspan=5, sticky="w", padx=10, pady=(0, 8))

        ctk.CTkLabel(self, text="Danh sách tài khoản", anchor="w",
                     font=ctk.CTkFont(weight="bold")).pack(fill="x", padx=12, pady=(8, 0))
        self.list_frame = ctk.CTkScrollableFrame(self, height=380)
        self.list_frame.pack(fill="both", expand=True, padx=10, pady=(2, 10))
        self.refresh()

    def _say(self, text, error=False):
        self.message.configure(text=text, text_color=("#d32f2f", "#ff6b6b") if error else ("#2e7d32", "#4caf50"))

    def _add(self):
        try:
            self.auth.create_user(self.actor, self.username.get(), self.password.get(),
                                  self.role_menu.get())
        except AuthError as exc:
            self._say(str(exc), error=True)
            return
        self.username.delete(0, "end")
        self.password.delete(0, "end")
        self._say("Đã thêm tài khoản.")
        self.refresh()

    def _toggle(self, user):
        try:
            self.auth.set_active(self.actor, user["user_id"], not user["is_active"])
        except AuthError as exc:
            self._say(str(exc), error=True)
            return
        self.refresh()

    def _delete(self, user):
        try:
            self.auth.delete_user(self.actor, user["user_id"])
        except AuthError as exc:
            self._say(str(exc), error=True)
            return
        self._say(f"Đã xóa tài khoản {user['username']}.")
        self.refresh()

    def refresh(self):
        for widget in self.list_frame.winfo_children():
            widget.destroy()
        for user in self.auth.list_users():
            row = ctk.CTkFrame(self.list_frame)
            row.pack(fill="x", pady=3, padx=4)
            state = "Hoạt động" if user["is_active"] else "Đã khóa"
            ctk.CTkLabel(row, anchor="w", width=360, text=(
                f"{user['username']}   ({ROLE_TEXT.get(user['role'], user['role'])})   {state}")
                ).pack(side="left", padx=10, pady=6)
            if user["user_id"] != self.actor["user_id"]:
                ctk.CTkButton(row, text="Xóa", width=70, fg_color="#b3261e",
                              command=lambda u=user: self._delete(u)).pack(side="right", padx=6)
                ctk.CTkButton(row, text="Mở khóa" if not user["is_active"] else "Khóa", width=80,
                              command=lambda u=user: self._toggle(u)).pack(side="right", padx=6)
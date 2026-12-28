"""Tab Trợ lý AI: hỏi đáp với LLM về số liệu giao thông hiện tại."""
import customtkinter as ctk

from ..llm_service import ChatService

QUICK_QUESTIONS = ("Tình hình giao thông hiện tại?", "Nên chỉnh đèn thế nào?", "Vì sao chênh lệch như vậy?")
WELCOME = ("Xin chào! Tôi có thể giải thích số liệu lưu lượng (PCU), độ chênh lệch giữa 2 cung đường và phân tích "
           "nên điều chỉnh đèn thế nào. Hãy đặt câu hỏi hoặc chọn một câu hỏi mẫu bên dưới.")
NO_KEY = ("Chưa cấu hình LLM_API_KEY trong file .env nên trợ lý AI chưa hoạt động.\n"
          "Sao chép .env.example thành .env, điền khóa API rồi khởi động lại chương trình.")
ERR_COLOR = ("#d32f2f", "#ff6b6b")
INFO_COLOR = ("gray30", "gray70")


class ChatTab(ctk.CTkFrame):
    def __init__(self, master, snapshot_provider, service=None):
        super().__init__(master, fg_color="transparent")
        self.service = service or ChatService()
        self._snapshot = snapshot_provider          # hàm trả về ảnh chụp số liệu hiện tại
        self._after_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 2))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text="Trợ lý AI", anchor="w",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(header, text="Xóa hội thoại", width=110, command=self.clear).grid(row=0, column=1)

        self.log = ctk.CTkTextbox(self, wrap="word")
        self.log.grid(row=1, column=0, sticky="nsew", padx=10, pady=4)
        self.log.configure(state="disabled")

        quick = ctk.CTkFrame(self, fg_color="transparent")
        quick.grid(row=2, column=0, sticky="ew", padx=10)
        for question in QUICK_QUESTIONS:
            ctk.CTkButton(quick, text=question, command=lambda q=question: self.send(q)
                          ).pack(side="left", padx=(0, 6), pady=2)

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=3, column=0, sticky="ew", padx=10, pady=(4, 0))
        row.grid_columnconfigure(0, weight=1)
        self.entry = ctk.CTkEntry(row, placeholder_text="Nhập câu hỏi rồi nhấn Enter...")
        self.entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.send_button = ctk.CTkButton(row, text="Gửi", width=80, command=self.send)
        self.send_button.grid(row=0, column=1)
        self.entry.bind("<Return>", lambda _event: self.send())

        self.status = ctk.CTkLabel(self, text="", anchor="w")
        self.status.grid(row=4, column=0, sticky="ew", padx=12, pady=(2, 8))

        self._append("AI", WELCOME if self.service.enabled else NO_KEY)
        self._after_id = self.after(200, self._poll)

    # ---------------- hiển thị ----------------
    def _append(self, who, text):
        self.log.configure(state="normal")
        self.log.insert("end", f"{who}: {text}\n\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _say(self, text, error=False):
        self.status.configure(text=text, text_color=ERR_COLOR if error else INFO_COLOR)

    # ---------------- thao tác ----------------
    def send(self, question=None):
        """Gửi câu hỏi (từ ô nhập, nút câu hỏi mẫu hoặc nút Hỏi AI ở tab Giám sát)."""
        text = (question if question is not None else self.entry.get()).strip()
        ok, reason = self.service.ask(text, self._snapshot())
        if not ok:
            self._say(reason, error=True)
            return
        self._append("Bạn", text)
        self.entry.delete(0, "end")
        self.send_button.configure(state="disabled")
        self._say("AI đang trả lời...")

    def clear(self):
        self.service.clear()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._append("AI", WELCOME if self.service.enabled else NO_KEY)
        self._say("")

    def _poll(self):
        result = self.service.take_result()
        if result:
            kind, text = result
            self._append("AI" if kind == "ok" else "Lỗi", text)
            self.send_button.configure(state="normal")
            self._say("", error=False)
        self._after_id = self.after(200, self._poll)

    def shutdown(self):
        if self._after_id is not None:
            self.after_cancel(self._after_id)
            self._after_id = None
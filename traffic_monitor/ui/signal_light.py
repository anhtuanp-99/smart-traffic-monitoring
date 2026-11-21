"""Widget đèn giao thông 3 màu (hộp đèn tối, hiển thị rõ ở cả giao diện sáng và tối)."""
import tkinter as tk

from ..signal_controller import GREEN, RED, YELLOW


class SignalLight(tk.Canvas):
    ON = {RED: "#ff3b30", YELLOW: "#ffcc00", GREEN: "#30d158"}
    OFF = "#5a5a5e"
    HOUSING = "#2f2f2f"

    def __init__(self, master):
        super().__init__(master, width=124, height=42, bg=self.HOUSING, highlightthickness=0)
        self.create_rectangle(0, 0, 124, 42, fill=self.HOUSING, outline="")
        self._lamps = {}
        for i, color in enumerate((RED, YELLOW, GREEN)):
            x = 8 + i * 38
            self._lamps[color] = self.create_oval(x, 5, x + 32, 37, fill=self.OFF, outline="")
        self._current = None

    def set_state(self, color):
        if color == self._current:
            return
        self._current = color
        for c, item in self._lamps.items():
            self.itemconfig(item, fill=self.ON[c] if c == color else self.OFF)
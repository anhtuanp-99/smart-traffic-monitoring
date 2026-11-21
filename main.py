"""Điểm khởi chạy:  python main.py  (đăng nhập -> giám sát, thống kê, quản trị)"""
from traffic_monitor.db.database import init_db
from traffic_monitor.ui.app import App


def main():
    init_db()
    App().mainloop()


if __name__ == "__main__":
    main()

"""Mở nguồn video (webcam / IP stream / file) và xử lý kích thước khung hình."""
import os
import re
from pathlib import Path

import cv2

from . import config

NETWORK_PREFIXES = ("http://", "https://", "rtsp://", "rtmp://")
# Khớp định dạng IPv4 (vd: 192.168.1.5) hoặc IPv4:port (vd: 192.168.1.5:8080)
_IP_PATTERN = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?$")


def resolve_source(text):
    """Chuẩn hóa chuỗi nhập vào thành nguồn video hợp lệ cho OpenCV:
    - Số ('0') -> Index webcam
    - IP ('192.168.x.x') -> 'http://192.168.x.x:8080/video'
    - URL đầy đủ ('http://...', 'rtsp://...') -> Giữ nguyên
    - Tên file ('video.mp4') -> Tìm trong thư mục video/ hoặc thư mục gốc
    """
    text = str(text).strip().strip('"').strip("'")
    if text.isdigit():
        return int(text)
    if text.lower().startswith(NETWORK_PREFIXES):
        return text
    if _IP_PATTERN.match(text):
        host = text if ":" in text else f"{text}:{config.DEFAULT_STREAM_PORT}"
        return f"http://{host}{config.DEFAULT_STREAM_PATH}"

    path = Path(text)
    if not path.is_absolute():
        for base in (config.VIDEO_DIR, config.BASE_DIR):
            candidate = base / text
            if candidate.exists():
                return str(candidate)
    return str(path)


def is_file_source(source):
    """Kiểm tra nguồn phát có phải là file cục bộ hay không."""
    return isinstance(source, str) and not source.lower().startswith(NETWORK_PREFIXES)


def open_video_capture(source):
    """Khởi tạo đối tượng VideoCapture và giảm buffer để hạn chế độ trễ stream."""
    if isinstance(source, int):
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(source, backend)
    else:
        cap = cv2.VideoCapture(source)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def resize_to_width(frame, width):
    """Thu nhỏ khung hình theo chiều rộng chuẩn trước khi đưa vào YOLO."""
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(frame, (width, int(h * width / w)))


def fit_to_box(frame, max_w, max_h):
    """Co giãn khung hình vừa khít khung hiển thị mà vẫn giữ đúng tỉ lệ."""
    h, w = frame.shape[:2]
    scale = min(max_w / w, max_h / h)
    return cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))))
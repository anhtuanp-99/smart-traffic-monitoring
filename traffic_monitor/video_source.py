"""Mở nguồn video (webcam / URL / file) và các hàm xử lý khung hình."""
import os
from pathlib import Path

import cv2

from . import config

NETWORK_PREFIXES = ("http://", "https://", "rtsp://", "rtmp://")


def resolve_source(text):
    """Chuyển chuỗi người dùng nhập thành nguồn video:
    '0' -> webcam, 'http://...' -> stream, 'ten.mp4' -> file (tìm trong video/)."""
    text = str(text).strip().strip('"').strip("'")
    if text.isdigit():
        return int(text)
    if text.lower().startswith(NETWORK_PREFIXES):
        return text
    path = Path(text)
    if not path.is_absolute():
        for base in (config.VIDEO_DIR, config.BASE_DIR):
            candidate = base / text
            if candidate.exists():
                return str(candidate)
    return str(path)


def is_file_source(source):
    return isinstance(source, str) and not source.lower().startswith(NETWORK_PREFIXES)


def open_video_capture(source):
    if isinstance(source, int):
        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(source, backend)
    else:
        cap = cv2.VideoCapture(source)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)     # giảm độ trễ khi stream
    return cap


def resize_to_width(frame, width):
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(frame, (width, int(h * width / w)))


def fit_to_box(frame, max_w, max_h):
    """Thu nhỏ/phóng to vừa khung hiển thị, giữ nguyên tỉ lệ."""
    h, w = frame.shape[:2]
    scale = min(max_w / w, max_h / h)
    return cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))))

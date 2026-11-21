"""Các hàm vẽ lên khung hình (cv2.putText không hỗ trợ dấu tiếng Việt nên dùng không dấu)."""
import cv2
import numpy as np

from . import config


def draw_count_line(frame, line_y, pct):
    width = frame.shape[1]
    cv2.line(frame, (0, line_y), (width, line_y), (0, 255, 255), 2)
    cv2.putText(frame, f"VACH DEM ({pct:.0f}%)", (10, max(line_y - 8, 15)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)


def draw_vehicle(frame, cx, cy, w, h, track_id, class_name):
    color = config.CLASS_COLORS.get(class_name, (0, 255, 0))
    x1, y1 = int(cx - w / 2), int(cy - h / 2)
    x2, y2 = int(cx + w / 2), int(cy + h / 2)
    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
    cv2.putText(frame, f"ID:{track_id} {class_name}", (x1, max(y1 - 6, 12)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)


def draw_trail(frame, points, direction):
    """Quỹ đạo tâm xe: xanh = đi ra xa (đếm), đỏ = đi về camera (không đếm)."""
    if len(points) >= 2:
        pts = np.array(points, dtype=np.int32).reshape(-1, 1, 2)
        cv2.polylines(frame, [pts], False, config.TRAIL_COLORS[direction], 2)


def draw_route_label(frame, route_id, active):
    overlay = frame.copy()
    cv2.rectangle(overlay, (8, 8), (300, 78), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)
    cv2.putText(frame, f"CUNG {route_id} | Xe tien ra xa: {active}", (16, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    cv2.line(frame, (16, 48), (46, 48), config.TRAIL_COLORS[config.DIR_AWAY], 3)
    cv2.putText(frame, "Di ra xa (dem)", (54, 52),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    cv2.line(frame, (16, 66), (46, 66), config.TRAIL_COLORS[config.DIR_TOWARD], 3)
    cv2.putText(frame, "Di ve camera (khong dem)", (54, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)

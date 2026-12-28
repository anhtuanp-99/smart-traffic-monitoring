"""Cấu hình tập trung. Chỉ cần sửa file này khi muốn đổi tham số."""
import os
from pathlib import Path

try:
    import torch
    DEVICE = "cuda:0" if torch.cuda.is_available() else "cpu"
except ImportError:
    DEVICE = "cpu"

# ==============================================================================
# 1. ĐƯỜNG DẪN
# ==============================================================================
BASE_DIR = Path(__file__).resolve().parent.parent      # thư mục gốc dự án
MODEL_PATH = BASE_DIR / "weights" / "best.pt"
VIDEO_DIR = BASE_DIR / "video"
LOG_DIR = BASE_DIR / "logs"


def load_dotenv(path):
    """Đọc file .env (dòng KEY=VALUE, bỏ dòng trống và dòng bắt đầu bằng #) vào os.environ.
    Không ghi đè biến môi trường đã có. Trả về các biến vừa nạp."""
    path = Path(path)
    if not path.is_file():
        return {}
    loaded = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded


load_dotenv(BASE_DIR / ".env")      # file .env chứa thông tin riêng, KHÔNG đưa lên Git (xem .env.example)

# ==============================================================================
# 2. MÔ HÌNH & TRACKING
# ==============================================================================
CLASS_NAMES = {0: "car", 1: "motorbike", 2: "bus", 3: "truck"}

# Màu BGR của khung nhận diện theo loại xe
CLASS_COLORS = {
    "car": (0, 255, 0),
    "motorbike": (0, 165, 255),
    "bus": (255, 0, 255),
    "truck": (255, 128, 0),
}

TRACKER_TYPE = "bytetrack.yaml"
CONFIDENCE_THRESHOLD = 0.35      # ngưỡng tự tin tối thiểu (35%)
PROCESS_WIDTH = 960              # khung hình được thu nhỏ về chiều rộng này trước khi xử lý (nhanh hơn)
YOLO_IMGSZ = 640                 # kích thước ảnh đưa vào YOLO (nhỏ hơn thì nhanh hơn nhưng kém chính xác hơn)
YOLO_HALF = False                # đặt True để chạy FP16 trên GPU cho nhanh hơn (thử sau khi đã chạy ổn)

# ==============================================================================
# 3. CÁC CUNG ĐƯỜNG (mỗi cung đường = 1 camera)
# ==============================================================================
# COUNT_LINE_PCT: vị trí vạch đếm, thang 0 - 100 theo CHIỀU CAO khung hình
#   0   = mép DƯỚI khung hình (chỗ xe bắt đầu ló vào)
#   100 = mép TRÊN khung hình (đoạn xa nhất, gần vạch dừng đèn đỏ)
#   Ví dụ 40 -> vạch nằm cách mép dưới 40% chiều cao khung hình.
#   Nên đặt thấp (30 - 50) để vạch xa đuôi hàng xe chờ đèn đỏ, tránh đếm thiếu.
#   Có thể kéo thanh trượt trên giao diện để chỉnh trực tiếp khi đang chạy.
DEFAULT_COUNT_LINE_PCT = 40

ROUTES = {
    1: {"name": "Cung đường 1", "default_source": "traffic_video_1.mp4",
        "count_line_pct": DEFAULT_COUNT_LINE_PCT},
    2: {"name": "Cung đường 2", "default_source": "traffic_video_2.mp4",
        "count_line_pct": DEFAULT_COUNT_LINE_PCT},
}

# ==============================================================================
# 4. HƯỚNG DI CHUYỂN & QUỸ ĐẠO
# ==============================================================================
# Camera quay từ phía sau: xe đi RA XA camera = tâm xe dịch LÊN trên khung hình
# -> xe này tham gia xếp hàng chờ đèn đỏ và được ĐẾM.
# Xe đi VỀ phía camera (dịch xuống dưới) thuộc chiều ngược lại: không đếm.
DIR_AWAY = "away"
DIR_TOWARD = "toward"
DIR_UNKNOWN = "unknown"

TRAIL_LENGTH = 30                # số điểm quỹ đạo lưu cho mỗi xe
DIRECTION_WINDOW = 15            # xác định hướng theo độ dời của tâm xe trong ~15 điểm gần nhất
DIRECTION_MIN_MOVE_RATIO = 0.015 # độ dời tối thiểu (tỉ lệ chiều cao khung hình) để kết luận hướng;
                                 # nhỏ hơn thì giữ hướng cũ (xe dừng chờ đèn đỏ không bị đổi màu)

# Màu quỹ đạo BGR: xanh = đi ra xa, đỏ = đi về phía camera, xám = chưa xác định
TRAIL_COLORS = {
    DIR_AWAY: (0, 255, 0),
    DIR_TOWARD: (0, 0, 255),
    DIR_UNKNOWN: (190, 190, 190),
}

# ==============================================================================
# 5. QUY ĐỔI XE -> ĐƠN VỊ XE MÁY (PCU, 1 xe máy = 1 đơn vị)
# ==============================================================================
# Giá trị khởi đầu, nên đối chiếu tài liệu giao thông và ghi rõ nguồn trong báo cáo.
PCU_WEIGHTS = {
    "motorbike": 1.0,
    "car": 3.0,
    "truck": 5.0,
    "bus": 6.0,
}

# ==============================================================================
# 6. GOM SỐ LIỆU & GỢI Ý ĐÈN
# ==============================================================================
BUCKET_SECONDS = 60              # mỗi 60s chốt 1 mốc lưu lượng (để test nhanh đặt 10)
WINDOW_BUCKETS = 5               # so sánh trung bình của 5 mốc gần nhất (= 5 phút)

# Gợi ý chỉ được kích hoạt khi CẢ HAI điều kiện đúng:
IMBALANCE_TRIGGER_PCT = 30       # cung đông hơn cung kia ít nhất 30% (tính theo PCU)
MIN_TOTAL_PCU_PER_MIN = 10       # tổng lưu lượng 2 cung >= mức này (PCU/phút), tránh so sánh số quá nhỏ

# ==============================================================================
# 7. ĐÈN GIAO THÔNG MÔ PHỎNG (giây). Nên bấm giờ một nút giao thật để điền vào.
# ==============================================================================
GREEN_DEFAULT_1 = 35             # xanh mặc định cung 1
GREEN_DEFAULT_2 = 35             # xanh mặc định cung 2
YELLOW = 3                       # vàng
ALL_RED = 2                      # đỏ chung giữa 2 pha (dọn nút giao)
MIN_GREEN = 20                   # xanh tối thiểu khi gợi ý
MAX_GREEN = 45                   # xanh tối đa khi gợi ý
# Chu kỳ mặc định = 2*(35+3+2) = 80s (nhánh đối diện của mỗi cung có pha giống hệt nên chỉ cần 2 pha).
# Khi gợi ý, chu kỳ giữ nguyên, chỉ chia lại thời gian xanh giữa 2 cung.

# ==============================================================================
# 8. VIDEO & GIAO DIỆN
# ==============================================================================
LOOP_VIDEO_FILES = True          # video file chạy hết thì tự phát lại từ đầu
FILE_TARGET_FPS = 20             # video file được lấy mẫu đều về tốc độ này (bằng camera điện thoại 20 FPS);
                                 # khung thừa chỉ giải mã rồi bỏ, không đưa vào YOLO

PANEL_VIDEO_WIDTH = 480          # kích thước ban đầu của khung video; sau đó tự giãn theo cửa sổ
PANEL_VIDEO_HEIGHT = 270
APPEARANCE_MODE = "light"        # giao diện: "light" (sáng), "dark" (tối) hoặc "system"
START_MAXIMIZED = True           # mở cửa sổ chính ở chế độ toàn màn hình (Windows)
UI_REFRESH_MS = 30
WINDOW_TITLE = "Giám sát giao thông - Mô phỏng ngã tư (YOLOv8 + ByteTrack)"

# ==============================================================================
# 9. XUẤT JSON
# ==============================================================================
EXPORT_INTERVAL_SECONDS = BUCKET_SECONDS
LOCATION_NAME = "Nut giao thong Da Nang - Mo phong 2 camera"

# ==============================================================================
# 10. CƠ SỞ DỮ LIỆU & TÀI KHOẢN
# ==============================================================================
_db_path = Path(os.getenv("DB_PATH") or "data/traffic.db")   # đổi bằng biến môi trường DB_PATH nếu cần
DB_PATH = _db_path if _db_path.is_absolute() else BASE_DIR / _db_path   # file SQLite (không đưa lên Git)
LLM_API_KEY = os.getenv("LLM_API_KEY", "")   # khóa API của LLM (chưa dùng), đặt trong .env
DB_WRITE_STATS = True            # ghi thống kê mỗi mốc 60s vào CSDL (False = chỉ ghi JSON)
MIN_USERNAME_LENGTH = 3
MAX_USERNAME_LENGTH = 32
MIN_PASSWORD_LENGTH = 6
PBKDF2_ITERATIONS = 200_000      # số vòng băm mật khẩu (PBKDF2-HMAC-SHA256)

# ==============================================================================
# 11. LLM: trợ lý AI hỏi đáp (khóa API đặt trong .env, xem .env.example)
# ==============================================================================
# Chỉ gọi API khi người dùng đặt câu hỏi ở tab "Trợ lý AI". Số giây đèn luôn do công thức tính;
# AI chỉ giải thích dựa trên số liệu hiện tại được gửi kèm. Không có khóa thì tab chỉ hiện hướng dẫn.
LLM_BASE_URL = os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1"   # API tương thích OpenAI
LLM_MODEL = os.getenv("LLM_MODEL") or "qwen/qwen3.8-27b"
LLM_TIMEOUT_SECONDS = 20         # quá thời gian này thì báo lỗi
LLM_MAX_TOKENS = 400             # giới hạn token đầu ra mỗi câu trả lời
CHAT_HISTORY_TURNS = 6           # số lượt hỏi đáp gần nhất được gửi kèm để AI nhớ ngữ cảnh
CHAT_COOLDOWN_SECONDS = 3        # giãn cách tối thiểu giữa 2 câu hỏi (tránh vượt hạn mức)
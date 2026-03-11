"""
模型配置文件
包含YOLOv12目标检测模型和PaddleOCR文字识别模型的路径配置
"""
from pathlib import Path

# 项目根目录
PROJECT_ROOT = Path(__file__).parent.parent

# 模型根目录
MODELS_DIR = PROJECT_ROOT / "models"

# =====================
# YOLOv12目标检测模型
# =====================
YOLO_MODEL_DIR = MODELS_DIR / "yolov12"

# YOLOv12轻量化模型权重路径
YOLO_WEIGHTS = YOLO_MODEL_DIR / "yolov12n.pt"

# YOLOv12模型配置文件
YOLO_CONFIG = YOLO_MODEL_DIR / "yolov12n.yaml"

# =====================
# PaddleOCR文字识别模型
# =====================
PADDLEOCR_MODEL_DIR = MODELS_DIR / "paddleocr"

# PaddleOCR版本
PADDLEOCR_VERSION = "2.7.0"

# PaddleOCR使用说明：首次使用自动下载模型到用户目录
# 可通过设置环境变量PADDLEOCR_HOME自定义模型路径
PADDLEOCR_USE_ANGLE_CLS = True  # 使用方向分类器
PADDLEOCR_LANG = "ch"  # 中文简体
PADDLEOCR_USE_GPU = False  # 默认使用CPU

# =====================
# 识别算法配置
# =====================
# 检测置信度阈值
DETECTION_CONFIDENCE = 0.7

# 离岗识别阈值（分钟）
ABSENT_THRESHOLD_MINUTES = 10

# 徘徊识别阈值（分钟）
LOITERING_THRESHOLD_MINUTES = 10

# 聚集识别阈值（人数）
GATHERING_LIGHT = 5    # 轻度聚集
GATHERING_MEDIUM = 10  # 中度聚集
GATHERING_URGENT = 20  # 严重聚集


def get_yolo_model_path() -> str:
    """
    获取YOLO模型权重路径

    Returns:
        模型权重文件路径字符串
    """
    if YOLO_WEIGHTS.exists():
        return str(YOLO_WEIGHTS)
    # 模型不存在时返回默认路径，由调用方处理
    return str(YOLO_WEIGHTS)


def get_paddleocr_config() -> dict:
    """
    获取PaddleOCR配置

    Returns:
        PaddleOCR初始化参数字典
    """
    return {
        "use_angle_cls": PADDLEOCR_USE_ANGLE_CLS,
        "lang": PADDLEOCR_LANG,
        "use_gpu": PADDLEOCR_USE_GPU,
    }

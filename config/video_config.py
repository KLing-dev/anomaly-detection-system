"""
视频配置文件
包含视频帧提取、分辨率、格式等配置参数
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

# =====================
# 视频帧提取配置
# =====================

# 帧提取速率（帧/秒）
FRAME_RATE = int(os.getenv("FRAME_RATE", "10"))

# 帧分辨率宽度
FRAME_WIDTH = 1920

# 帧分辨率高度
FRAME_HEIGHT = 1080

# 帧分辨率（宽x高格式）
FRAME_RESOLUTION = f"{FRAME_WIDTH}x{FRAME_HEIGHT}"

# =====================
# 视频流配置
# =====================

# RTSP/HTTP-FLV流断连重连间隔（秒）
STREAM_RECONNECT_INTERVAL = 3

# 最大重连次数
STREAM_MAX_RECONNECT_ATTEMPTS = 10

# 视频流超时时间（秒）
STREAM_TIMEOUT = 30

# =====================
# 本地视频支持格式
# =====================

# 支持的视频文件扩展名
VIDEO_EXTENSIONS = [".mp4", ".avi", ".mkv", ".mov"]

# =====================
# 帧处理配置
# =====================

# 是否启用灰度校正
ENABLE_GRAY_CORRECTION = True

# 图像质量（JPEG压缩质量）
IMAGE_QUALITY = 95

# 帧提取超时时间（秒）
FRAME_EXTRACT_TIMEOUT = 1


def get_frame_rate() -> int:
    """
    获取帧提取速率

    Returns:
        帧率（帧/秒）
    """
    return FRAME_RATE


def get_frame_resolution() -> tuple:
    """
    获取帧分辨率

    Returns:
        (宽度, 高度)元组
    """
    return (FRAME_WIDTH, FRAME_HEIGHT)


def is_supported_video_format(file_path: str) -> bool:
    """
    检查是否为支持的视频格式

    Args:
        file_path: 视频文件路径

    Returns:
        是否支持
    """
    path = Path(file_path)
    return path.suffix.lower() in VIDEO_EXTENSIONS

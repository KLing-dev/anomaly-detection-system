"""
帧预处理模块
提供帧缩放、灰度校正等功能
"""

import cv2
import numpy as np
from typing import Tuple, Optional

from config.video_config import (
    FRAME_WIDTH,
    FRAME_HEIGHT,
    ENABLE_GRAY_CORRECTION,
    IMAGE_QUALITY
)


class FrameProcessor:
    """
    帧预处理器
    负责帧的缩放、灰度校正等预处理操作
    """

    def __init__(
        self,
        target_width: int = FRAME_WIDTH,
        target_height: int = FRAME_HEIGHT,
        enable_gray_correction: bool = ENABLE_GRAY_CORRECTION
    ):
        """
        初始化帧预处理器

        Args:
            target_width: 目标宽度（默认1920）
            target_height: 目标高度（默认1080）
            enable_gray_correction: 是否启用灰度校正（默认True）
        """
        self.target_width = target_width
        self.target_height = target_height
        self.enable_gray_correction = enable_gray_correction

    def process(self, frame: np.ndarray) -> np.ndarray:
        """
        处理单帧图像

        Args:
            frame: 输入帧（OpenCV格式：BGR）

        Returns:
            处理后的帧
        """
        if frame is None:
            raise ValueError("输入帧为空")

        # 缩放为1080P
        frame = self.resize(frame)

        # 灰度校正
        if self.enable_gray_correction:
            frame = self.gray_correction(frame)

        return frame

    def resize(self, frame: np.ndarray) -> np.ndarray:
        """
        缩放帧为目标分辨率

        Args:
            frame: 输入帧

        Returns:
            缩放后的帧
        """
        current_height, current_width = frame.shape[:2]

        # 如果已经是目标分辨率，直接返回
        if current_width == self.target_width and current_height == self.target_height:
            return frame

        # 使用INTER_CUBIC进行高质量缩放
        resized = cv2.resize(
            frame,
            (self.target_width, self.target_height),
            interpolation=cv2.INTER_CUBIC
        )

        return resized

    def gray_correction(self, frame: np.ndarray) -> np.ndarray:
        """
        灰度校正
        使用自适应直方图均衡化提升图像质量

        Args:
            frame: 输入帧（BGR格式）

        Returns:
            灰度校正后的帧（BGR格式）
        """
        # 转换为YUV色彩空间
        yuv = cv2.cvtColor(frame, cv2.COLOR_BGR2YUV)

        # 对Y通道（亮度）进行自适应直方图均衡化
        yuv[:, :, 0] = cv2.equalizeHist(yuv[:, :, 0])

        # 转换回BGR色彩空间
        corrected = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR)

        return corrected

    def encode_to_base64(self, frame: np.ndarray) -> str:
        """
        将帧编码为Base64字符串（用于预览传输）

        Args:
            frame: 帧数据

        Returns:
            Base64编码字符串
        """
        import base64

        # 编码为JPEG格式
        _, buffer = cv2.imencode(
            '.jpg',
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, IMAGE_QUALITY]
        )

        # 转换为Base64
        base64_str = base64.b64encode(buffer).decode('utf-8')

        return base64_str

    def decode_from_base64(self, base64_str: str) -> np.ndarray:
        """
        从Base64字符串解码为帧

        Args:
            base64_str: Base64编码字符串

        Returns:
            解码后的帧
        """
        import base64

        # 解码Base64
        buffer = base64.b64decode(base64_str)

        # 解码为图像
        frame = cv2.imdecode(np.frombuffer(buffer, np.uint8), cv2.IMREAD_COLOR)

        return frame

    def get_frame_info(self, frame: np.ndarray) -> dict:
        """
        获取帧信息

        Args:
            frame: 帧数据

        Returns:
            帧信息字典
        """
        if frame is None:
            return {"valid": False, "message": "帧为空"}

        height, width = frame.shape[:2]
        channels = frame.shape[2] if len(frame.shape) > 2 else 1
        dtype = str(frame.dtype)

        return {
            "valid": True,
            "width": width,
            "height": height,
            "channels": channels,
            "dtype": dtype,
            "size_bytes": frame.nbytes
        }

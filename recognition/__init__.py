"""
识别算法模块包
包含YOLOv12目标检测和PaddleOCR文字识别
提供横幅违规、人员离岗、人员徘徊、人员聚集等识别功能
"""

from recognition.model_loader import ModelLoader, get_model_loader

__all__ = [
    "ModelLoader",
    "get_model_loader",
]

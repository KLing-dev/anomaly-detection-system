"""
模型加载器模块
提供YOLOv12目标检测模型和PaddleOCR文字识别模型的单例加载
加载失败记录ERROR日志，若涉及告警则推送至对应分模块队列
"""

from typing import Any, Dict, Optional
from pathlib import Path

import numpy as np
from loguru import logger

from config.model_config import (
    get_yolo_model_path,
    get_paddleocr_config,
    DETECTION_CONFIDENCE,
    YOLO_WEIGHTS,
    PADDLEOCR_VERSION,
)

# 全局模型加载器实例
_model_loader: Optional["ModelLoader"] = None


class ModelLoader:
    """
    YOLOv12和PaddleOCR模型加载器
    采用单例模式避免重复加载，支持模型热加载失败告警推送
    """

    def __init__(self):
        """初始化模型加载器"""
        self._yolo_model = None
        self._paddle_ocr = None
        self._is_yolo_loaded = False
        self._is_paddle_loaded = False

        # 加载配置
        self._detection_confidence = DETECTION_CONFIDENCE
        self._yolo_model_path = get_yolo_model_path()

    def load_yolo(self) -> bool:
        """
        加载YOLOv12目标检测模型

        采用单例模式，模型已加载则跳过
        加载失败记录ERROR日志

        Returns:
            bool: 加载是否成功
        """
        if self._is_yolo_loaded and self._yolo_model is not None:
            logger.debug("[ModelLoader] YOLOv12模型已加载，跳过")
            return True

        try:
            # 导入ultralytics（YOLOv12）
            from ultralytics import YOLO

            # 检查模型文件是否存在
            if not YOLO_WEIGHTS.exists():
                logger.error(
                    f"[ModelLoader] YOLOv12模型文件不存在: {YOLO_WEIGHTS}",
                    extra={"model": "yolov12"}
                )
                return False

            # 加载YOLOv12模型
            self._yolo_model = YOLO(str(YOLO_WEIGHTS))
            self._is_yolo_loaded = True

            logger.info(
                f"[ModelLoader] YOLOv12模型加载成功: {YOLO_WEIGHTS}",
                extra={"model": "yolov12"}
            )
            return True

        except ImportError as e:
            logger.error(
                f"[ModelLoader] ultralytics库未安装: {e}",
                extra={"model": "yolov12"}
            )
            return False
        except Exception as e:
            logger.error(
                f"[ModelLoader] YOLOv12模型加载失败: {e}",
                extra={"model": "yolov12"}
            )
            return False

    def load_paddleocr(self) -> bool:
        """
        加载PaddleOCR文字识别模型

        采用单例模式，模型已加载则跳过
        加载失败记录ERROR日志

        Returns:
            bool: 加载是否成功
        """
        if self._is_paddle_loaded and self._paddle_ocr is not None:
            logger.debug("[ModelLoader] PaddleOCR模型已加载，跳过")
            return True

        try:
            # 导入PaddleOCR
            from paddleocr import PaddleOCR

            # 获取PaddleOCR配置
            ocr_config = get_paddleocr_config()

            # 初始化PaddleOCR
            self._paddle_ocr = PaddleOCR(**ocr_config, show_log=False)
            self._is_paddle_loaded = True

            logger.info(
                f"[ModelLoader] PaddleOCR模型加载成功 (版本: {PADDLEOCR_VERSION})",
                extra={"model": "paddleocr", "version": PADDLEOCR_VERSION}
            )
            return True

        except ImportError as e:
            logger.error(
                f"[ModelLoader] PaddleOCR库未安装: {e}",
                extra={"model": "paddleocr"}
            )
            return False
        except Exception as e:
            logger.error(
                f"[ModelLoader] PaddleOCR模型加载失败: {e}",
                extra={"model": "paddleocr"}
            )
            return False

    def load_all(self) -> Dict[str, bool]:
        """
        加载所有模型（YOLOv12和PaddleOCR）

        Returns:
            Dict[str, bool]: 各模型加载结果
        """
        results = {
            "yolo": self.load_yolo(),
            "paddleocr": self.load_paddleocr()
        }

        # 记录加载结果摘要
        success_count = sum(results.values())
        total_count = len(results)

        if success_count == total_count:
            logger.info(
                f"[ModelLoader] 所有模型加载成功 ({success_count}/{total_count})"
            )
        else:
            failed_models = [k for k, v in results.items() if not v]
            logger.warning(
                f"[ModelLoader] 部分模型加载失败: {failed_models} "
                f"({success_count}/{total_count})"
            )

        return results

    def detect_objects(
        self,
        image: np.ndarray,
        conf_threshold: Optional[float] = None,
        iou_threshold: float = 0.45,
    ) -> Optional[np.ndarray]:
        """
        使用YOLOv12进行目标检测

        Args:
            image: 输入图像（numpy数组）
            conf_threshold: 置信度阈值（默认使用配置值）
            iou_threshold: IOU阈值

        Returns:
            Optional[np.ndarray]: 检测结果，格式为[N, 6]的numpy数组
                                每行: [x1, y1, x2, y2, score, class_id]
                                失败返回None
        """
        # 确保模型已加载
        if not self._is_yolo_loaded or self._yolo_model is None:
            if not self.load_yolo():
                logger.error(
                    "[ModelLoader] YOLOv12模型未加载，无法进行检测"
                )
                return None

        # 使用默认置信度阈值
        if conf_threshold is None:
            conf_threshold = self._detection_confidence

        try:
            # 执行推理
            results = self._yolo_model.predict(
                image,
                conf=conf_threshold,
                iou=iou_threshold,
                verbose=False,
            )

            # 解析检测结果
            if results is None or len(results) == 0:
                return None

            # 提取检测框
            result = results[0]
            if result.boxes is None or len(result.boxes) == 0:
                return None

            # 转换为[N, 6]格式
            boxes = result.boxes.xyxy.cpu().numpy()  # x1, y1, x2, y2
            scores = result.boxes.conf.cpu().numpy()  # 置信度
            class_ids = result.boxes.cls.cpu().numpy()  # 类别ID

            # 拼接结果
            detections = np.column_stack([boxes, scores, class_ids])

            logger.debug(
                f"[ModelLoader] YOLOv12检测完成: {len(detections)}个检测框",
                extra={"detection_count": len(detections)}
            )

            return detections

        except Exception as e:
            logger.error(f"[ModelLoader] YOLOv12检测失败: {e}")
            return None

    def detect_person(self, image: np.ndarray) -> Optional[np.ndarray]:
        """
        检测图像中的人员目标

        过滤出类别为"person"的检测结果

        Args:
            image: 输入图像

        Returns:
            Optional[np.ndarray]: 人员检测结果，格式为[N, 6]
        """
        all_detections = self.detect_objects(image)

        if all_detections is None or len(all_detections) == 0:
            return None

        # 假设人员类别ID为0（YOLOv12默认）
        # 实际使用时需根据模型类别定义调整
        person_class_id = 0
        person_detections = all_detections[
            all_detections[:, 5] == person_class_id
        ]

        if len(person_detections) == 0:
            return None

        logger.debug(
            f"[ModelLoader] 人员检测完成: {len(person_detections)}人",
            extra={"person_count": len(person_detections)}
        )

        return person_detections

    def detect_banner(self, image: np.ndarray) -> Optional[np.ndarray]:
        """
        检测图像中的横幅目标

        根据违规横幅检测场景，过滤可能为横幅的检测结果
        实际类别ID需根据训练模型确定

        Args:
            image: 输入图像

        Returns:
            Optional[np.ndarray]: 横幅检测结果，格式为[N, 6]
        """
        all_detections = self.detect_objects(image)

        if all_detections is None or len(all_detections) == 0:
            return None

        # 横幅类别ID（需根据实际训练模型确定，假设为1）
        # 这里返回所有检测结果，由调用方过滤
        return all_detections

    def recognize_text(
        self,
        image: np.ndarray,
        roi: Optional[tuple] = None,
    ) -> list:
        """
        使用PaddleOCR识别图像中的文字

        Args:
            image: 输入图像
            roi: 感兴趣区域，格式为(x1, y1, x2, y2)，可选

        Returns:
            list: 识别结果列表，每个元素为[文字内容, 置信度, 坐标]
                  空列表表示未识别到文字
        """
        # 确保模型已加载
        if not self._is_paddle_loaded or self._paddle_ocr is None:
            if not self.load_paddleocr():
                logger.error(
                    "[ModelLoader] PaddleOCR模型未加载，无法进行文字识别"
                )
                return []

        try:
            # 如果指定了ROI，裁剪图像
            if roi is not None:
                x1, y1, x2, y2 = roi
                # 确保坐标在图像范围内
                h, w = image.shape[:2]
                x1, y1 = max(0, x1), max(0, y1)
                x2, y2 = min(w, x2), min(h, y2)
                image = image[y1:y2, x1:x2]

            # 执行OCR识别
            results = self._paddle_ocr.ocr(image, cls=True)

            # 解析结果
            if results is None or len(results) == 0 or results[0] is None:
                return []

            # 提取文字和置信度
            ocr_results = []
            for line in results[0]:
                box = line[0]  # 文字框坐标
                text = line[1][0]  # 文字内容
                confidence = line[1][1]  # 置信度

                ocr_results.append({
                    "text": text,
                    "confidence": confidence,
                    "box": box,
                })

            logger.debug(
                f"[ModelLoader] PaddleOCR识别完成: {len(ocr_results)}段文字",
                extra={"text_count": len(ocr_results)}
            )

            return ocr_results

        except Exception as e:
            logger.error(f"[ModelLoader] PaddleOCR识别失败: {e}")
            return []

    def get_model_status(self) -> Dict[str, Any]:
        """
        获取模型加载状态

        Returns:
            Dict[str, Any]: 模型状态信息
        """
        return {
            "yolo": {
                "loaded": self._is_yolo_loaded,
                "model_path": str(YOLO_WEIGHTS),
                "confidence_threshold": self._detection_confidence,
            },
            "paddleocr": {
                "loaded": self._is_paddle_loaded,
                "version": PADDLEOCR_VERSION,
            }
        }

    @property
    def yolo_loaded(self) -> bool:
        """检查YOLO模型是否已加载"""
        return self._is_yolo_loaded

    @property
    def paddle_loaded(self) -> bool:
        """检查PaddleOCR模型是否已加载"""
        return self._is_paddle_loaded


def get_model_loader() -> ModelLoader:
    """
    获取全局模型加载器实例（单例模式）

    Returns:
        ModelLoader: 模型加载器实例
    """
    global _model_loader

    if _model_loader is None:
        _model_loader = ModelLoader()
        logger.info("[ModelLoader] 创建模型加载器实例")

    return _model_loader


async def push_alarm_on_model_load_failure(
    model_name: str,
    failure_reason: str,
) -> bool:
    """
    模型加载失败时推送告警到对应队列

    Args:
        model_name: 模型名称（yolov12/paddleocr）
        failure_reason: 失败原因

    Returns:
        bool: 告警推送是否成功
    """
    try:
        from datetime import datetime
        from mq.producer import get_producer
        from config.mq_config import AlarmQueue

        producer = await get_producer()

        # 根据模型类型选择告警队列
        if model_name.lower() == "yolov12":
            queue_name = AlarmQueue.WARNING_BANNER.value
        elif model_name.lower() == "paddleocr":
            queue_name = AlarmQueue.WARNING_BANNER.value
        else:
            queue_name = AlarmQueue.WARNING_BANNER.value

        # 构建告警消息
        message = {
            "alarm_time": datetime.now().isoformat(),
            "event_id": f"model_load_failure_{model_name}",
            "alarm_type": "banner",
            "content": f"模型加载失败: {model_name}, 原因: {failure_reason}",
            "message_id": f"model_fail_{model_name}_{datetime.now().timestamp()}",
            "source_id": "system",
            "confidence": 1.0,
        }

        # 发送告警
        success = await producer.publish_message(queue_name, message)

        if success:
            logger.info(
                f"[ModelLoader] 模型加载失败告警已推送: {model_name}",
                extra={"queue_name": queue_name}
            )
        else:
            logger.error(
                f"[ModelLoader] 模型加载失败告警推送失败: {model_name}"
            )

        return success

    except Exception as e:
        logger.error(
            f"[ModelLoader] 推送模型加载失败告警时异常: {e}",
            extra={"model_name": model_name}
        )
        return False

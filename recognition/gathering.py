"""
人员聚集识别模块
区域人员计数，三级等级判定（轻5/中10/紧20人）
等级变更/解除告警，向warning_gathering队列投递告警
"""

import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from enum import Enum

import numpy as np
from loguru import logger

from recognition.model_loader import get_model_loader
from config.model_config import (
    GATHERING_LIGHT,
    GATHERING_MEDIUM,
    GATHERING_URGENT,
)
from config.mq_config import AlarmQueue
from mq.producer import get_producer
from mq.utils import generate_message_id


class GatheringLevel(Enum):
    """聚集等级枚举"""
    NORMAL = "normal"   # 正常
    LIGHT = "light"    # 轻度聚集（5人）
    MEDIUM = "medium"   # 中度聚集（10人）
    URGENT = "urgent"   # 严重聚集（20人）


class GatheringRecognizer:
    """
    人员聚集识别器
    统计区域内人员数量，根据三级等级判定触发告警
    支持等级变更告警和解除告警
    """

    def __init__(
        self,
        light_threshold: int = GATHERING_LIGHT,
        medium_threshold: int = GATHERING_MEDIUM,
        urgent_threshold: int = GATHERING_URGENT,
        alarm_interval: int = 300,  # 同等级告警间隔（秒）
    ):
        """
        初始化聚集识别器

        Args:
            light_threshold: 轻度聚集阈值（人数）
            medium_threshold: 中度聚集阈值（人数）
            urgent_threshold: 严重聚集阈值（人数）
            alarm_interval: 同等级告警间隔（秒）
        """
        self._light_threshold = light_threshold
        self._medium_threshold = medium_threshold
        self._urgent_threshold = urgent_threshold
        self._alarm_interval = alarm_interval

        # 获取模型加载器
        self._model_loader = get_model_loader()

        # 状态追踪（按视频源）
        self._source_status: Dict[str, Dict[str, Any]] = {}

        logger.info(
            f"[GatheringRecognizer] 初始化完成，聚集阈值: "
            f"轻={light_threshold}, 中={medium_threshold}, 紧={urgent_threshold}"
        )

    def _get_level(self, person_count: int) -> GatheringLevel:
        """
        根据人数获取聚集等级

        Args:
            person_count: 人数

        Returns:
            GatheringLevel: 聚集等级
        """
        if person_count >= self._urgent_threshold:
            return GatheringLevel.URGENT
        elif person_count >= self._medium_threshold:
            return GatheringLevel.MEDIUM
        elif person_count >= self._light_threshold:
            return GatheringLevel.LIGHT
        else:
            return GatheringLevel.NORMAL

    def _get_level_name(self, level: GatheringLevel) -> str:
        """
        获取等级名称

        Args:
            level: 聚集等级

        Returns:
            str: 等级名称
        """
        level_names = {
            GatheringLevel.NORMAL: "正常",
            GatheringLevel.LIGHT: "轻度聚集",
            GatheringLevel.MEDIUM: "中度聚集",
            GatheringLevel.URGENT: "严重聚集",
        }
        return level_names.get(level, "未知")

    def _init_source_status(self, source_id: str) -> None:
        """
        初始化视频源状态

        Args:
            source_id: 视频源ID
        """
        if source_id not in self._source_status:
            self._source_status[source_id] = {
                "current_level": GatheringLevel.NORMAL,
                "last_alarm_time": 0.0,
                "last_level": GatheringLevel.NORMAL,
                "alarm_count": 0,
            }

    async def recognize(
        self,
        image: np.ndarray,
        source_id: str,
        frame_time: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        执行人员聚集识别

        Args:
            image: 输入图像
            source_id: 视频源ID
            frame_time: 帧时间（默认当前时间）

        Returns:
            Optional[Dict[str, Any]]: 识别结果
        """
        start_time = time.time()

        if frame_time is None:
            frame_time = datetime.now()

        current_time = time.time()

        try:
            # 步骤1：检测人员
            person_detections = self._model_loader.detect_person(image)

            if person_detections is None:
                person_count = 0
            else:
                person_count = len(person_detections)

            logger.debug(
                f"[GatheringRecognizer] 检测到 {person_count} 人: "
                f"source_id={source_id}"
            )

            # 步骤2：初始化状态
            self._init_source_status(source_id)
            status = self._source_status[source_id]

            # 步骤3：计算当前等级
            current_level = self._get_level(person_count)
            previous_level = status["current_level"]

            # 更新当前等级
            status["current_level"] = current_level

            # 步骤4：判断是否触发告警
            alarm_triggered = False
            alarm_type = ""
            content = ""

            # 聚集等级高于正常才可能告警
            if current_level != GatheringLevel.NORMAL:
                # 检查告警冷却
                last_alarm = status.get("last_alarm_time", 0)

                # 触发告警条件：
                # 1. 等级升级（从低等级变为高等级）
                # 2. 同等级告警间隔超过配置
                level_upgraded = self._is_level_upgraded(previous_level, current_level)
                time_elapsed = current_time - last_alarm >= self._alarm_interval

                if level_upgraded or time_elapsed:
                    alarm_triggered = True
                    alarm_type = current_level.value

                    # 告警内容
                    level_name = self._get_level_name(current_level)
                    content = f"人员聚集预警: {level_name}，当前人数: {person_count}人"

                    # 更新告警时间
                    status["last_alarm_time"] = current_time
                    status["alarm_count"] += 1
                    status["last_level"] = current_level

            # 步骤5：检查是否解除告警
            resolved = False
            resolved_content = ""

            # 如果之前有告警（等级高于正常），现在变为正常
            if previous_level != GatheringLevel.NORMAL and current_level == GatheringLevel.NORMAL:
                resolved = True
                resolved_content = f"人员聚集已解除，聚集人数恢复正常: {person_count}人"

                # 重置告警状态
                status["last_alarm_time"] = 0.0
                status["last_level"] = GatheringLevel.NORMAL

            # 步骤6：推送告警
            if alarm_triggered:
                event_id = generate_message_id()

                success = await self._push_alarm(
                    alarm_time=frame_time,
                    event_id=event_id,
                    content=content,
                    source_id=source_id,
                    alarm_type=alarm_type,
                    person_count=person_count,
                    level=current_level,
                )

                if success:
                    elapsed = time.time() - start_time
                    logger.info(
                        f"[GatheringRecognizer] 聚集告警: "
                        f"source_id={source_id}, 等级={current_level.value}, "
                        f"人数={person_count}, 耗时={elapsed:.2f}s"
                    )

                    return {
                        "event_id": event_id,
                        "alarm_time": frame_time.isoformat(),
                        "source_id": source_id,
                        "content": content,
                        "alarm_type": alarm_type,
                        "person_count": person_count,
                        "level": current_level.value,
                        "elapsed_time": elapsed,
                    }

            # 步骤7：推送解除告警
            if resolved:
                await self._push_resolved_alarm(
                    source_id=source_id,
                    frame_time=frame_time,
                    person_count=person_count,
                    previous_level=previous_level,
                )

            elapsed = time.time() - start_time
            logger.debug(
                f"[GatheringRecognizer] 识别完成: source_id={source_id}, "
                f"人数={person_count}, 等级={current_level.value}, "
                f"耗时={elapsed:.2f}s"
            )

            return {
                "source_id": source_id,
                "person_count": person_count,
                "level": current_level.value,
                "previous_level": previous_level.value if previous_level else "normal",
                "elapsed_time": elapsed,
            }

        except Exception as e:
            logger.error(
                f"[GatheringRecognizer] 聚集识别异常: {e}",
                extra={"source_id": source_id}
            )
            return None

    def _is_level_upgraded(
        self,
        previous_level: GatheringLevel,
        current_level: GatheringLevel,
    ) -> bool:
        """
        判断等级是否升级

        Args:
            previous_level: 之前的等级
            current_level: 当前的等级

        Returns:
            bool: 是否升级
        """
        level_order = [
            GatheringLevel.NORMAL,
            GatheringLevel.LIGHT,
            GatheringLevel.MEDIUM,
            GatheringLevel.URGENT,
        ]

        try:
            prev_idx = level_order.index(previous_level)
            curr_idx = level_order.index(current_level)
            return curr_idx > prev_idx
        except ValueError:
            return False

    async def _push_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
        alarm_type: str,
        person_count: int,
        level: GatheringLevel,
    ) -> bool:
        """
        推送聚集告警到消息队列

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID
            alarm_type: 告警类型
            person_count: 人数
            level: 聚集等级

        Returns:
            bool: 推送是否成功
        """
        try:
            producer = await get_producer()

            # 获取阈值信息
            thresholds = {
                "light": self._light_threshold,
                "medium": self._medium_threshold,
                "urgent": self._urgent_threshold,
            }

            message = {
                "alarm_time": alarm_time.isoformat(),
                "event_id": event_id,
                "alarm_type": "gathering",
                "content": content,
                "message_id": generate_message_id(),
                "source_id": source_id,
                "gathering_info": {
                    "alarm_type": alarm_type,
                    "person_count": person_count,
                    "level": level.value,
                    "level_name": self._get_level_name(level),
                    "thresholds": thresholds,
                }
            }

            success = await producer.publish_message(
                AlarmQueue.WARNING_GATHERING.value,
                message
            )

            return success

        except Exception as e:
            logger.error(
                f"[GatheringRecognizer] 推送告警失败: {e}",
                extra={"source_id": source_id, "event_id": event_id}
            )
            return False

    async def _push_resolved_alarm(
        self,
        source_id: str,
        frame_time: datetime,
        person_count: int,
        previous_level: GatheringLevel,
    ) -> bool:
        """
        推送聚集解除告警

        Args:
            source_id: 视频源ID
            frame_time: 当前时间
            person_count: 当前人数
            previous_level: 之前的等级

        Returns:
            bool: 推送是否成功
        """
        try:
            event_id = generate_message_id()
            level_name = self._get_level_name(previous_level)
            content = f"人员聚集已解除，{level_name}恢复正常，当前人数: {person_count}人"

            producer = await get_producer()

            message = {
                "alarm_time": frame_time.isoformat(),
                "event_id": event_id,
                "alarm_type": "gathering_resolved",
                "content": content,
                "message_id": generate_message_id(),
                "source_id": source_id,
                "gathering_info": {
                    "person_count": person_count,
                    "previous_level": previous_level.value,
                    "previous_level_name": self._get_level_name(previous_level),
                }
            }

            success = await producer.publish_message(
                AlarmQueue.WARNING_GATHERING.value,
                message
            )

            if success:
                logger.info(
                    f"[GatheringRecognizer] 聚集告警已解除: "
                    f"source_id={source_id}, 人数={person_count}"
                )

            return success

        except Exception as e:
            logger.error(
                f"[GatheringRecognizer] 推送解除告警失败: {e}",
                extra={"source_id": source_id}
            )
            return False

    def reset_source(self, source_id: str) -> None:
        """
        重置指定视频源的聚集状态

        Args:
            source_id: 视频源ID
        """
        if source_id in self._source_status:
            del self._source_status[source_id]

        logger.info(f"[GatheringRecognizer] 重置聚集状态: source_id={source_id}")

    def get_status(self, source_id: str) -> Dict[str, Any]:
        """
        获取聚集识别状态

        Args:
            source_id: 视频源ID

        Returns:
            Dict[str, Any]: 状态信息
        """
        self._init_source_status(source_id)
        status = self._source_status[source_id]

        return {
            "source_id": source_id,
            "current_level": status["current_level"].value,
            "last_alarm_time": status.get("last_alarm_time", 0),
            "alarm_count": status.get("alarm_count", 0),
            "thresholds": {
                "light": self._light_threshold,
                "medium": self._medium_threshold,
                "urgent": self._urgent_threshold,
            }
        }


# 全局识别器实例
_recognizer: Optional[GatheringRecognizer] = None


def get_gathering_recognizer() -> GatheringRecognizer:
    """
    获取全局聚集识别器实例

    Returns:
        GatheringRecognizer: 聚集识别器
    """
    global _recognizer

    if _recognizer is None:
        _recognizer = GatheringRecognizer()
        logger.info("[GatheringRecognizer] 创建全局识别器实例")

    return _recognizer

"""
人员离岗识别模块
通过面部匹配判定在岗状态，离岗时长统计
支持首次告警、持续告警、解除告警
向warning_absent队列投递告警
"""

import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set
from enum import Enum

import numpy as np
from loguru import logger

from recognition.model_loader import get_model_loader
from config.model_config import ABSENT_THRESHOLD_MINUTES
from config.mq_config import AlarmQueue
from mq.producer import get_producer
from mq.utils import generate_message_id


class AbsentStatus(Enum):
    """离岗状态枚举"""
    ON_DUTY = "on_duty"       # 在岗
    FIRST_ALARM = "first_alarm"    # 首次告警
    CONTINUOUS_ALARM = "continuous_alarm"  # 持续告警
    RESOLVED = "resolved"     # 告警解除


class PersonStatus:
    """人员在岗状态追踪"""

    def __init__(self, person_id: str):
        """
        初始化人员状态

        Args:
            person_id: 人员ID（基于面部特征）
        """
        self.person_id = person_id
        self.last_seen_time = time.time()
        self.first_absent_time: Optional[float] = None
        self.is_on_duty = True
        self.alarm_count = 0  # 告警次数

    def update_presence(self) -> None:
        """更新人员 presence 状态为在岗"""
        self.last_seen_time = time.time()
        if not self.is_on_duty:
            # 从离岗恢复为在岗
            self.is_on_duty = True
            self.first_absent_time = None
            logger.info(
                f"[AbsentRecognizer] 人员恢复在岗: person_id={self.person_id}"
            )

    def update_absence(self) -> None:
        """更新人员离岗状态"""
        if self.is_on_duty:
            # 首次离岗
            self.is_on_duty = False
            self.first_absent_time = time.time()
            logger.info(
                f"[AbsentRecognizer] 人员首次离岗: person_id={self.person_id}"
            )

    def get_absent_duration(self) -> float:
        """
        获取离岗时长（秒）

        Returns:
            float: 离岗时长
        """
        if self.first_absent_time is None:
            return 0.0
        return time.time() - self.first_absent_time


class AbsentRecognizer:
    """
    人员离岗识别器
    基于面部检测和跟踪，统计离岗时长
    支持首次告警、持续告警、解除告警
    """

    def __init__(
        self,
        absent_threshold_minutes: int = ABSENT_THRESHOLD_MINUTES,
        continuous_alarm_interval: int = 300,  # 持续告警间隔（秒）
        required_person_count: int = 1,  # 要求的在岗人数
    ):
        """
        初始化离岗识别器

        Args:
            absent_threshold_minutes: 离岗阈值（分钟）
            continuous_alarm_interval: 持续告警间隔（秒）
            required_person_count: 要求的在岗人数
        """
        self._absent_threshold = absent_threshold_minutes * 60  # 转换为秒
        self._continuous_alarm_interval = continuous_alarm_interval
        self._required_person_count = required_person_count

        # 获取模型加载器
        self._model_loader = get_model_loader()

        # 人员状态追踪
        self._person_status: Dict[str, PersonStatus] = {}

        # 告警状态追踪
        self._last_alarm_time: Dict[str, float] = {}  # source_id -> 上次告警时间
        self._last_continuous_alarm_time: Dict[str, float] = {}  # source_id -> 上次持续告警时间

        # 告警冷却时间（秒）
        self._alarm_cooldown = 60
        self._resolved_cooldown = 30  # 解除告警冷却时间

        logger.info(
            f"[AbsentRecognizer] 初始化完成，离岗阈值: "
            f"{absent_threshold_minutes}分钟，要求人数: {required_person_count}"
        )

    def _extract_face_features(
        self,
        image: np.ndarray,
        bbox: List[float],
    ) -> str:
        """
        提取面部特征生成人员ID

        这里简化处理，实际应使用面部识别模型

        Args:
            image: 输入图像
            bbox: 人脸边界框

        Returns:
            str: 人员ID（基于特征简化的字符串）
        """
        # 简化实现：使用边界框位置和图像特征生成ID
        x1, y1, x2, y2 = [int(v) for v in bbox]

        # 确保坐标在图像范围内
        h, w = image.shape[:2]
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)

        # 裁剪人脸区域
        face_roi = image[y1:y2, x1:x2]

        if face_roi.size == 0:
            return f"unknown_{x1}_{y1}"

        # 简化：使用人脸区域均值作为伪特征
        face_mean = float(np.mean(face_roi))

        # 生成人员ID（实际应使用面部识别模型）
        person_id = f"person_{int(face_mean)}_{face_roi.shape[0]}_{face_roi.shape[1]}"

        return person_id

    def _match_face(
        self,
        current_faces: List[Dict[str, Any]],
    ) -> Set[str]:
        """
        匹配当前检测到的人脸与已追踪人员

        Args:
            current_faces: 当前检测到的人脸列表

        Returns:
            Set[str]: 匹配到的人员ID集合
        """
        matched_ids = set()

        # 简化实现：直接返回所有检测到的人脸ID
        for face in current_faces:
            if "person_id" in face:
                matched_ids.add(face["person_id"])

        return matched_ids

    async def recognize(
        self,
        image: np.ndarray,
        source_id: str,
        frame_time: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        执行人员离岗识别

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
                person_detections = np.array([])

            person_count = len(person_detections)

            logger.debug(
                f"[AbsentRecognizer] 检测到 {person_count} 人: "
                f"source_id={source_id}"
            )

            # 步骤2：更新人员状态
            # 简化处理：将所有检测到的人员都标记为在岗
            for i, detection in enumerate(person_detections):
                bbox = detection[:4].tolist()
                person_id = self._extract_face_features(image, bbox)

                if person_id not in self._person_status:
                    self._person_status[person_id] = PersonStatus(person_id)

                self._person_status[person_id].update_presence()

            # 步骤3：检查离岗人员
            absent_persons = []
            on_duty_count = 0

            for person_id, status in self._person_status.items():
                # 更新离岗状态
                if current_time - status.last_seen_time > 30:  # 30秒未出现视为离岗
                    status.update_absence()

                # 统计离岗时长
                if not status.is_on_duty:
                    absent_duration = status.get_absent_duration()

                    if absent_duration >= self._absent_threshold:
                        absent_persons.append({
                            "person_id": person_id,
                            "absent_duration": absent_duration,
                            "absent_minutes": int(absent_duration / 60),
                        })
                else:
                    on_duty_count += 1

            # 步骤4：判断是否触发告警
            # 实际应比较 required_person_count 和应该在岗的人数
            # 这里简化：如果有人员离岗时长超过阈值则告警
            alarm_triggered = False
            alarm_type = None
            content = ""

            if absent_persons:
                # 按离岗时长排序
                absent_persons.sort(key=lambda x: x["absent_duration"], reverse=True)
                worst_absent = absent_persons[0]

                # 检查是否首次告警
                last_alarm = self._last_alarm_time.get(source_id, 0)
                last_continuous = self._last_continuous_alarm_time.get(source_id, 0)

                if current_time - last_alarm >= self._alarm_cooldown:
                    if status.alarm_count == 0:
                        # 首次告警
                        alarm_type = AbsentStatus.FIRST_ALARM
                        content = (
                            f"检测到人员离岗: {worst_absent['person_id']}, "
                            f"离岗时长: {worst_absent['absent_minutes']}分钟"
                        )
                        status.alarm_count += 1

                    elif current_time - last_continuous >= self._continuous_alarm_interval:
                        # 持续告警
                        alarm_type = AbsentStatus.CONTINUOUS_ALARM
                        content = (
                            f"人员持续离岗: {worst_absent['person_id']}, "
                            f"累计离岗: {worst_absent['absent_minutes']}分钟"
                        )

                    if alarm_type:
                        alarm_triggered = True
                        self._last_alarm_time[source_id] = current_time

                        if alarm_type == AbsentStatus.CONTINUOUS_ALARM:
                            self._last_continuous_alarm_time[source_id] = current_time

            # 步骤5：推送告警
            if alarm_triggered and alarm_type:
                event_id = generate_message_id()

                success = await self._push_alarm(
                    alarm_time=frame_time,
                    event_id=event_id,
                    content=content,
                    source_id=source_id,
                    alarm_type=alarm_type.value,
                    absent_persons=absent_persons,
                )

                if success:
                    elapsed = time.time() - start_time
                    logger.info(
                        f"[AbsentRecognizer] 离岗告警: "
                        f"source_id={source_id}, 类型={alarm_type.value}, "
                        f"耗时={elapsed:.2f}s"
                    )

                    return {
                        "event_id": event_id,
                        "alarm_time": frame_time.isoformat(),
                        "source_id": source_id,
                        "content": content,
                        "alarm_type": alarm_type.value,
                        "absent_persons": absent_persons,
                        "on_duty_count": on_duty_count,
                        "elapsed_time": elapsed,
                    }

            # 步骤6：检查是否需要解除告警
            # 如果之前有告警，但现在所有人都已返回
            if source_id in self._last_alarm_time:
                resolved_time = self._last_alarm_time.get(source_id, 0)
                if current_time - resolved_time > self._resolved_cooldown:
                    # 检查是否所有人都在岗
                    all_on_duty = all(
                        status.is_on_duty for status in self._person_status.values()
                    )

                    if all_on_duty and person_count >= self._required_person_count:
                        # 推送解除告警
                        await self._push_resolved_alarm(
                            source_id=source_id,
                            frame_time=frame_time,
                        )

            elapsed = time.time() - start_time
            logger.debug(
                f"[AbsentRecognizer] 识别完成: source_id={source_id}, "
                f"在岗={on_duty_count}, 离岗={len(absent_persons)}, "
                f"耗时={elapsed:.2f}s"
            )

            return {
                "source_id": source_id,
                "person_count": person_count,
                "on_duty_count": on_duty_count,
                "absent_count": len(absent_persons),
                "absent_persons": absent_persons,
                "elapsed_time": elapsed,
            }

        except Exception as e:
            logger.error(
                f"[AbsentRecognizer] 离岗识别异常: {e}",
                extra={"source_id": source_id}
            )
            return None

    async def _push_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
        alarm_type: str,
        absent_persons: List[Dict[str, Any]],
    ) -> bool:
        """
        推送离岗告警到消息队列

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID
            alarm_type: 告警类型
            absent_persons: 离岗人员列表

        Returns:
            bool: 推送是否成功
        """
        try:
            producer = await get_producer()

            message = {
                "alarm_time": alarm_time.isoformat(),
                "event_id": event_id,
                "alarm_type": "absent",
                "content": content,
                "message_id": generate_message_id(),
                "source_id": source_id,
                "absent_info": {
                    "alarm_type": alarm_type,
                    "absent_persons": absent_persons,
                }
            }

            success = await producer.publish_message(
                AlarmQueue.WARNING_ABSENT.value,
                message
            )

            return success

        except Exception as e:
            logger.error(
                f"[AbsentRecognizer] 推送告警失败: {e}",
                extra={"source_id": source_id, "event_id": event_id}
            )
            return False

    async def _push_resolved_alarm(
        self,
        source_id: str,
        frame_time: datetime,
    ) -> bool:
        """
        推送解除告警

        Args:
            source_id: 视频源ID
            frame_time: 当前时间

        Returns:
            bool: 推送是否成功
        """
        try:
            event_id = generate_message_id()
            content = "人员已返回岗位，离岗告警解除"

            producer = await get_producer()

            message = {
                "alarm_time": frame_time.isoformat(),
                "event_id": event_id,
                "alarm_type": "absent_resolved",
                "content": content,
                "message_id": generate_message_id(),
                "source_id": source_id,
            }

            success = await producer.publish_message(
                AlarmQueue.WARNING_ABSENT.value,
                message
            )

            if success:
                # 清除告警状态
                self._last_alarm_time.pop(source_id, None)
                self._last_continuous_alarm_time.pop(source_id, None)

                logger.info(
                    f"[AbsentRecognizer] 离岗告警已解除: source_id={source_id}"
                )

            return success

        except Exception as e:
            logger.error(
                f"[AbsentRecognizer] 推送解除告警失败: {e}",
                extra={"source_id": source_id}
            )
            return False

    def reset_source(self, source_id: str) -> None:
        """
        重置指定视频源的离岗状态

        Args:
            source_id: 视频源ID
        """
        self._last_alarm_time.pop(source_id, None)
        self._last_continuous_alarm_time.pop(source_id, None)
        logger.info(f"[AbsentRecognizer] 重置离岗状态: source_id={source_id}")

    def get_status(self, source_id: str) -> Dict[str, Any]:
        """
        获取离岗识别状态

        Args:
            source_id: 视频源ID

        Returns:
            Dict[str, Any]: 状态信息
        """
        on_duty = sum(1 for s in self._person_status.values() if s.is_on_duty)
        absent = len(self._person_status) - on_duty

        return {
            "source_id": source_id,
            "total_persons": len(self._person_status),
            "on_duty_count": on_duty,
            "absent_count": absent,
            "last_alarm_time": self._last_alarm_time.get(source_id),
        }


# 全局识别器实例
_recognizer: Optional[AbsentRecognizer] = None


def get_absent_recognizer() -> AbsentRecognizer:
    """
    获取全局离岗识别器实例

    Returns:
        AbsentRecognizer: 离岗识别器
    """
    global _recognizer

    if _recognizer is None:
        _recognizer = AbsentRecognizer()
        logger.info("[AbsentRecognizer] 创建全局识别器实例")

    return _recognizer

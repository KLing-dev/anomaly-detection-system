"""
人员徘徊识别模块
使用ByteTrack跟踪区域内人员，统计停留时长
向warning_loitering队列投递告警
"""

import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np
from loguru import logger

from recognition.model_loader import get_model_loader
from config.model_config import LOITERING_THRESHOLD_MINUTES
from config.mq_config import AlarmQueue
from video.tracker import ByteTracker
from mq.producer import get_producer
from mq.utils import generate_message_id


class LoiteringStatus:
    """人员徘徊状态追踪"""

    def __init__(self, track_id: int):
        """
        初始化徘徊状态

        Args:
            track_id: 跟踪ID
        """
        self.track_id = track_id
        self.first_seen_time = time.time()
        self.last_seen_time = time.time()
        self.total_tracked_time = 0.0  # 累计追踪时间
        self.is_alarmed = False
        self.alarm_count = 0

    def update(self) -> None:
        """更新最后看到的时间"""
        self.last_seen_time = time.time()

    def get_loitering_duration(self) -> float:
        """
        获取当前停留时长（秒）

        Returns:
            float: 停留时长
        """
        return self.last_seen_time - self.first_seen_time


class LoiteringRecognizer:
    """
    人员徘徊识别器
    使用ByteTrack跟踪人员，统计在区域内停留时长
    超过阈值则触发告警
    """

    def __init__(
        self,
        loitering_threshold_minutes: int = LOITERING_THRESHOLD_MINUTES,
        alarm_interval: int = 300,  # 告警间隔（秒）
        disappeared_threshold: int = 30,  # 人员消失判定阈值（秒）
    ):
        """
        初始化徘徊识别器

        Args:
            loitering_threshold_minutes: 徘徊阈值（分钟）
            alarm_interval: 告警间隔（秒）
            disappeared_threshold: 人员消失判定阈值（秒）
        """
        self._loitering_threshold = loitering_threshold_minutes * 60  # 转换为秒
        self._alarm_interval = alarm_interval
        self._disappeared_threshold = disappeared_threshold

        # 获取模型加载器
        self._model_loader = get_model_loader()

        # 跟踪器字典（按视频源）
        self._trackers: Dict[str, ByteTracker] = {}

        # 徘徊状态追踪（按视频源和跟踪ID）
        self._loitering_status: Dict[str, Dict[int, LoiteringStatus]] = {}

        # 告警状态追踪
        self._last_alarm_time: Dict[str, float] = {}

        # 告警冷却时间（秒）
        self._alarm_cooldown = 60

        logger.info(
            f"[LoiteringRecognizer] 初始化完成，徘徊阈值: "
            f"{loitering_threshold_minutes}分钟"
        )

    def _get_tracker(self, source_id: str) -> ByteTracker:
        """
        获取指定视频源的跟踪器

        Args:
            source_id: 视频源ID

        Returns:
            ByteTracker: 跟踪器实例
        """
        if source_id not in self._trackers:
            self._trackers[source_id] = ByteTracker(
                track_thresh=0.5,
                track_buffer=30,
                match_thresh=0.8,
                frame_rate=10
            )
            self._loitering_status[source_id] = {}

            logger.info(
                f"[LoiteringRecognizer] 创建跟踪器: source_id={source_id}"
            )

        return self._trackers[source_id]

    async def recognize(
        self,
        image: np.ndarray,
        source_id: str,
        frame_time: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        执行人员徘徊识别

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

            if person_detections is None or len(person_detections) == 0:
                # 无人员检测结果
                logger.debug(
                    f"[LoiteringRecognizer] 未检测到人员: source_id={source_id}"
                )

                # 更新所有追踪目标状态
                if source_id in self._loitering_status:
                    self._update_disappeared_tracks(source_id, current_time)

                return {
                    "source_id": source_id,
                    "person_count": 0,
                    "loitering_count": 0,
                    "elapsed_time": time.time() - start_time,
                }

            # 步骤2：更新跟踪器
            tracker = self._get_tracker(source_id)
            track_results = tracker.update(person_detections)

            logger.debug(
                f"[LoiteringRecognizer] 跟踪结果: {len(track_results)}人, "
                f"source_id={source_id}"
            )

            # 步骤3：更新徘徊状态
            current_track_ids = set()
            loitering_tracks = []

            for track in track_results:
                track_id = track.track_id
                current_track_ids.add(track_id)

                # 获取或创建徘徊状态
                if source_id not in self._loitering_status:
                    self._loitering_status[source_id] = {}

                if track_id not in self._loitering_status[source_id]:
                    self._loitering_status[source_id][track_id] = LoiteringStatus(
                        track_id
                    )

                # 更新状态
                status = self._loitering_status[source_id][track_id]
                status.update()

                # 检查是否在徘徊
                loitering_duration = status.get_loitering_duration()

                if loitering_duration >= self._loitering_threshold:
                    loitering_tracks.append({
                        "track_id": track_id,
                        "loitering_duration": loitering_duration,
                        "loitering_minutes": int(loitering_duration / 60),
                        "bbox": track.bbox,
                    })

            # 步骤4：清理消失的追踪目标
            self._update_disappeared_tracks(source_id, current_time, current_track_ids)

            # 步骤5：触发告警
            person_count = len(track_results)
            loitering_count = len(loitering_tracks)

            alarm_triggered = False
            content = ""

            if loitering_tracks and person_count > 0:
                # 检查告警冷却
                last_alarm = self._last_alarm_time.get(source_id, 0)

                if current_time - last_alarm >= self._alarm_cooldown:
                    # 取停留时间最长的
                    worst_loitering = max(
                        loitering_tracks,
                        key=lambda x: x["loitering_duration"]
                    )

                    # 标记已告警
                    for track in loitering_tracks:
                        if track["track_id"] in self._loitering_status[source_id]:
                            self._loitering_status[source_id][track["track_id"]].is_alarmed = True
                            self._loitering_status[source_id][track["track_id"]].alarm_count += 1

                    alarm_triggered = True
                    self._last_alarm_time[source_id] = current_time

                    content = (
                        f"检测到人员徘徊: 停留{worst_loitering['loitering_minutes']}分钟, "
                        f"徘徊人数: {loitering_count}人"
                    )

            # 步骤6：推送告警
            if alarm_triggered:
                event_id = generate_message_id()

                success = await self._push_alarm(
                    alarm_time=frame_time,
                    event_id=event_id,
                    content=content,
                    source_id=source_id,
                    loitering_tracks=loitering_tracks,
                    total_persons=person_count,
                )

                if success:
                    elapsed = time.time() - start_time
                    logger.info(
                        f"[LoiteringRecognizer] 徘徊告警: "
                        f"source_id={source_id}, 徘徊人数={loitering_count}, "
                        f"耗时={elapsed:.2f}s"
                    )

                    return {
                        "event_id": event_id,
                        "alarm_time": frame_time.isoformat(),
                        "source_id": source_id,
                        "content": content,
                        "loitering_tracks": loitering_tracks,
                        "total_persons": person_count,
                        "elapsed_time": elapsed,
                    }

            elapsed = time.time() - start_time
            logger.debug(
                f"[LoiteringRecognizer] 识别完成: source_id={source_id}, "
                f"总人数={person_count}, 徘徊人数={loitering_count}, "
                f"耗时={elapsed:.2f}s"
            )

            return {
                "source_id": source_id,
                "person_count": person_count,
                "loitering_count": loitering_count,
                "loitering_tracks": loitering_tracks,
                "elapsed_time": elapsed,
            }

        except Exception as e:
            logger.error(
                f"[LoiteringRecognizer] 徘徊识别异常: {e}",
                extra={"source_id": source_id}
            )
            return None

    def _update_disappeared_tracks(
        self,
        source_id: str,
        current_time: float,
        current_track_ids: Optional[set] = None,
    ) -> None:
        """
        更新已消失的追踪目标状态

        Args:
            source_id: 视频源ID
            current_time: 当前时间
            current_track_ids: 当前存在的跟踪ID集合
        """
        if source_id not in self._loitering_status:
            return

        if current_track_ids is None:
            current_track_ids = set()

        # 检查每个追踪目标
        disappeared_tracks = []

        for track_id, status in self._loitering_status[source_id].items():
            if track_id not in current_track_ids:
                # 目标已消失，检查是否需要清理
                disappeared_time = current_time - status.last_seen_time

                if disappeared_time > self._disappeared_threshold + self._loitering_threshold:
                    disappeared_tracks.append(track_id)

        # 清理消失的追踪目标
        for track_id in disappeared_tracks:
            del self._loitering_status[source_id][track_id]

            if disappeared_tracks:
                logger.debug(
                    f"[LoiteringRecognizer] 清理消失追踪目标: "
                    f"source_id={source_id}, count={len(disappeared_tracks)}"
                )

    async def _push_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
        loitering_tracks: List[Dict[str, Any]],
        total_persons: int,
    ) -> bool:
        """
        推送徘徊告警到消息队列

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID
            loitering_tracks: 徘徊人员列表
            total_persons: 总人数

        Returns:
            bool: 推送是否成功
        """
        try:
            producer = await get_producer()

            # 计算最长停留时间
            max_duration = 0
            if loitering_tracks:
                max_duration = max(t["loitering_duration"] for t in loitering_tracks)

            message = {
                "alarm_time": alarm_time.isoformat(),
                "event_id": event_id,
                "alarm_type": "loitering",
                "content": content,
                "message_id": generate_message_id(),
                "source_id": source_id,
                "loitering_info": {
                    "loitering_count": len(loitering_tracks),
                    "total_persons": total_persons,
                    "max_loitering_duration": max_duration,
                    "loitering_tracks": [
                        {
                            "track_id": t["track_id"],
                            "loitering_minutes": t["loitering_minutes"],
                        }
                        for t in loitering_tracks
                    ],
                }
            }

            success = await producer.publish_message(
                AlarmQueue.WARNING_LOITERING.value,
                message
            )

            return success

        except Exception as e:
            logger.error(
                f"[LoiteringRecognizer] 推送告警失败: {e}",
                extra={"source_id": source_id, "event_id": event_id}
            )
            return False

    def reset_source(self, source_id: str) -> None:
        """
        重置指定视频源的徘徊状态

        Args:
            source_id: 视频源ID
        """
        if source_id in self._loitering_status:
            self._loitering_status[source_id].clear()

        if source_id in self._trackers:
            self._trackers[source_id].reset()

        self._last_alarm_time.pop(source_id, None)

        logger.info(f"[LoiteringRecognizer] 重置徘徊状态: source_id={source_id}")

    def get_status(self, source_id: str) -> Dict[str, Any]:
        """
        获取徘徊识别状态

        Args:
            source_id: 视频源ID

        Returns:
            Dict[str, Any]: 状态信息
        """
        total_tracks = 0
        loitering_tracks = 0

        if source_id in self._loitering_status:
            total_tracks = len(self._loitering_status[source_id])

            for status in self._loitering_status[source_id].values():
                if status.get_loitering_duration() >= self._loitering_threshold:
                    loitering_tracks += 1

        return {
            "source_id": source_id,
            "total_tracked": total_tracks,
            "loitering_count": loitering_tracks,
            "threshold_minutes": self._loitering_threshold / 60,
            "last_alarm_time": self._last_alarm_time.get(source_id),
        }


# 全局识别器实例
_recognizer: Optional[LoiteringRecognizer] = None


def get_loitering_recognizer() -> LoiteringRecognizer:
    """
    获取全局徘徊识别器实例

    Returns:
        LoiteringRecognizer: 徘徊识别器
    """
    global _recognizer

    if _recognizer is None:
        _recognizer = LoiteringRecognizer()
        logger.info("[LoiteringRecognizer] 创建全局识别器实例")

    return _recognizer

"""
ByteTrack人员跟踪器模块
集成ByteTrack进行人员跟踪，返回跟踪ID和边界框
"""

from typing import List, Dict, Any, Optional
from dataclasses import dataclass

import numpy as np
from loguru import logger

# ByteTrack相关导入
try:
    from bytetracker import BYTETracker
    BYTETRACK_AVAILABLE = True
except ImportError:
    BYTETRACK_AVAILABLE = False
    logger.warning(
        "[ByteTracker] ByteTrack未安装，将使用简化跟踪器"
    )


@dataclass
class TrackResult:
    """跟踪结果数据结构"""
    track_id: int
    bbox: List[float]  # [x1, y1, x2, y2]
    score: float
    class_id: int


class ByteTracker:
    """
    ByteTrack人员跟踪器
    用于视频中的人员跟踪，返回跟踪ID和边界框
    """

    def __init__(
        self,
        track_thresh: float = 0.5,
        track_buffer: int = 30,
        match_thresh: float = 0.8,
        frame_rate: int = 30
    ):
        """
        初始化ByteTrack跟踪器

        Args:
            track_thresh: 跟踪阈值，低于此阈值的检测框不会被跟踪
            track_buffer: 跟踪缓冲帧数
            match_thresh: 匹配阈值
            frame_rate: 视频帧率
        """
        self.track_thresh = track_thresh
        self.track_buffer = track_buffer
        self.match_thresh = match_thresh
        self.frame_rate = frame_rate

        # 初始化ByteTracker
        if BYTETRACK_AVAILABLE:
            self._tracker = BYTETracker(
                track_thresh=track_thresh,
                track_buffer=track_buffer,
                match_thresh=match_thresh,
                frame_rate=frame_rate
            )
            logger.info(
                f"[ByteTracker] ByteTrack跟踪器初始化成功: "
                f"track_thresh={track_thresh}, buffer={track_buffer}"
            )
        else:
            self._tracker = None
            logger.warning(
                "[ByteTracker] 使用简化跟踪器（无跟踪功能）"
            )

        # 跟踪帧计数
        self._frame_count = 0

    def update(
        self,
        detections: np.ndarray,
        frame: Optional[np.ndarray] = None
    ) -> List[TrackResult]:
        """
        更新跟踪器

        Args:
            detections: 检测结果，格式为[N, 6]的numpy数组
                       每行格式: [x1, y1, x2, y2, score, class_id]
            frame: 当前帧图像（可选，用于可视化）

        Returns:
            跟踪结果列表，每个元素包含track_id、bbox、score、class_id
        """
        self._frame_count += 1

        if detections is None or len(detections) == 0:
            return []

        # 确保检测结果格式正确
        if not isinstance(detections, np.ndarray):
            detections = np.array(detections)

        # 格式校验：[N, 6] - x1, y1, x2, y2, score, class_id
        if detections.ndim != 2 or detections.shape[1] < 5:
            logger.warning(
                f"[ByteTracker] 检测结果格式错误: {detections.shape}"
            )
            return []

        # 提取有效检测（过滤低分）
        valid_detections = detections[detections[:, 4] >= self.track_thresh]

        if len(valid_detections) == 0:
            return []

        if self._tracker is not None:
            # 使用ByteTrack进行跟踪
            if detections.shape[1] >= 6:
                # 包含类别信息
                online_targets = self._tracker.update(
                    valid_detections,
                    frame
                )
            else:
                # 只包含bbox和分数，假设类别为0（人）
                dets_with_class = np.zeros((len(valid_detections), 6))
                dets_with_class[:, :4] = valid_detections[:, :4]
                dets_with_class[:, 4] = valid_detections[:, 4]
                dets_with_class[:, 5] = 0  # 类别0：人
                online_targets = self._tracker.update(dets_with_class, frame)

            # 转换为TrackResult
            results = []
            for target in online_targets:
                results.append(TrackResult(
                    track_id=int(target.track_id),
                    bbox=target.tlbr.tolist(),  # [x1, y1, x2, y2]
                    score=float(target.score),
                    class_id=int(target.class_id)
                ))

            return results
        else:
            # 简化跟踪器：返回检测结果作为跟踪结果
            return self._simple_track(valid_detections)

    def _simple_track(self, detections: np.ndarray) -> List[TrackResult]:
        """
        简化跟踪器（当ByteTrack不可用时使用）

        Args:
            detections: 检测结果

        Returns:
            跟踪结果列表
        """
        results = []
        for i, det in enumerate(detections):
            results.append(TrackResult(
                track_id=i,  # 简化为检测索引作为ID
                bbox=det[:4].tolist(),
                score=float(det[4]),
                class_id=int(det[5]) if len(det) > 5 else 0
            ))

        return results

    def reset(self) -> None:
        """
        重置跟踪器状态
        """
        self._frame_count = 0
        if self._tracker is not None:
            # ByteTrack可能有reset方法
            try:
                self._tracker.reset()
            except Exception:
                pass

        logger.debug("[ByteTracker] 跟踪器已重置")

    def get_frame_count(self) -> int:
        """
        获取已处理的帧数

        Returns:
            帧数
        """
        return self._frame_count

    def get_track_info(self) -> Dict[str, Any]:
        """
        获取跟踪器信息

        Returns:
            跟踪器信息字典
        """
        return {
            "track_thresh": self.track_thresh,
            "track_buffer": self.track_buffer,
            "match_thresh": self.match_thresh,
            "frame_rate": self.frame_rate,
            "frame_count": self._frame_count,
            "bytetrack_available": BYTETRACK_AVAILABLE
        }


class MultiCameraTracker:
    """
    多相机跟踪器管理器
    管理多个视频源的跟踪器
    """

    def __init__(self, default_config: Optional[Dict[str, Any]] = None):
        """
        初始化多相机跟踪器

        Args:
            default_config: 默认跟踪器配置
        """
        self.default_config = default_config or {
            "track_thresh": 0.5,
            "track_buffer": 30,
            "match_thresh": 0.8,
            "frame_rate": 30
        }

        self._trackers: Dict[str, ByteTracker] = {}

    def get_tracker(
        self,
        source_id: str,
        config: Optional[Dict[str, Any]] = None
    ) -> ByteTracker:
        """
        获取指定视频源的跟踪器

        Args:
            source_id: 视频源ID
            config: 跟踪器配置（可选，使用默认配置）

        Returns:
            ByteTracker对象
        """
        if source_id not in self._trackers:
            tracker_config = {**self.default_config, **(config or {})}
            self._trackers[source_id] = ByteTracker(**tracker_config)

            logger.debug(
                f"[MultiCameraTracker] 创建跟踪器: source_id={source_id}"
            )

        return self._trackers[source_id]

    def remove_tracker(self, source_id: str) -> bool:
        """
        移除指定视频源的跟踪器

        Args:
            source_id: 视频源ID

        Returns:
            是否移除成功
        """
        if source_id in self._trackers:
            self._trackers[source_id].reset()
            del self._trackers[source_id]

            logger.debug(
                f"[MultiCameraTracker] 移除跟踪器: source_id={source_id}"
            )
            return True

        return False

    def reset_all(self) -> None:
        """
        重置所有跟踪器
        """
        for tracker in self._trackers.values():
            tracker.reset()

        logger.info("[MultiCameraTracker] 所有跟踪器已重置")

    def get_all_trackers(self) -> Dict[str, ByteTracker]:
        """
        获取所有跟踪器

        Returns:
            跟踪器字典
        """
        return self._trackers.copy()

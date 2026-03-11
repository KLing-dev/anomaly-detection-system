"""
视频流解析器模块
提供RTSP/HTTP-FLV流和本地视频文件的解析
支持断连自动重连、帧提取、Base64预览等功能
"""

import os
import time
import queue
import threading
from typing import Optional, Callable, Dict, Any, Tuple
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass

import cv2
import numpy as np
from loguru import logger
import ffmpeg

from config.video_config import (
    FRAME_RATE,
    FRAME_WIDTH,
    FRAME_HEIGHT,
    STREAM_RECONNECT_INTERVAL,
    STREAM_MAX_RECONNECT_ATTEMPTS,
    STREAM_TIMEOUT,
    VIDEO_EXTENSIONS,
    FRAME_EXTRACT_TIMEOUT
)
from video.frame_processor import FrameProcessor


@dataclass
class FrameData:
    """帧数据结构"""
    frame: np.ndarray
    source_id: str
    timestamp: datetime
    frame_index: int


class StreamParser:
    """
    视频流解析器
    支持RTSP/HTTP-FLV流和本地视频文件（MP4/AVI）
    具备断连自动重连功能
    """

    def __init__(
        self,
        source_id: str,
        source_type: str,
        source_url: str,
        frame_rate: int = FRAME_RATE,
        frame_processor: Optional[FrameProcessor] = None
    ):
        """
        初始化视频流解析器

        Args:
            source_id: 视频源ID
            source_type: 视频源类型（local/rtsp/http_flv）
            source_url: 视频地址或本地文件路径
            frame_rate: 帧提取速率（默认10fps）
            frame_processor: 帧预处理器（可选）
        """
        self.source_id = source_id
        self.source_type = source_type
        self.source_url = source_url
        self.frame_rate = frame_rate
        self.frame_processor = frame_processor or FrameProcessor()

        # OpenCV视频捕获对象
        self._cap: Optional[cv2.VideoCapture] = None

        # 状态标志
        self._is_parsing = False
        self._is_paused = False
        self._reconnect_attempts = 0

        # 帧提取控制
        self._frame_interval = 1.0 / frame_rate
        self._last_frame_time = 0.0
        self._frame_index = 0

        # 回调函数
        self._frame_callback: Optional[Callable[[FrameData], None]] = None
        self._error_callback: Optional[Callable[[str], None]] = None

        # 本地视频循环播放
        self._loop_local_video = True

    def start(self) -> bool:
        """
        启动视频流解析

        Returns:
            是否启动成功
        """
        if self._is_parsing:
            logger.warning(
                f"[StreamParser] 视频流已在解析中: source_id={self.source_id}"
            )
            return True

        # 校验视频源
        if not self._validate_source():
            return False

        # 初始化视频捕获
        if not self._init_capture():
            return False

        self._is_parsing = True
        self._reconnect_attempts = 0

        # 启动解析线程
        self._parse_thread = threading.Thread(
            target=self._parse_loop,
            daemon=True,
            name=f"StreamParser-{self.source_id}"
        )
        self._parse_thread.start()

        logger.info(
            f"[StreamParser] 视频流解析已启动: source_id={self.source_id}, "
            f"source_type={self.source_type}, frame_rate={self.frame_rate}"
        )

        return True

    def stop(self) -> None:
        """
        停止视频流解析
        """
        self._is_parsing = False

        if self._cap is not None:
            self._cap.release()
            self._cap = None

        logger.info(
            f"[StreamParser] 视频流解析已停止: source_id={self.source_id}"
        )

    def pause(self) -> None:
        """
        暂停帧提取
        """
        self._is_paused = True
        logger.debug(f"[StreamParser] 帧提取已暂停: source_id={self.source_id}")

    def resume(self) -> None:
        """
        恢复帧提取
        """
        self._is_paused = False
        logger.debug(f"[StreamParser] 帧提取已恢复: source_id={self.source_id}")

    def is_parsing(self) -> bool:
        """
        检查是否正在解析

        Returns:
            是否正在解析
        """
        return self._is_parsing

    def set_frame_callback(
        self,
        callback: Callable[[FrameData], None]
    ) -> None:
        """
        设置帧回调函数

        Args:
            callback: 回调函数，接收FrameData对象
        """
        self._frame_callback = callback

    def set_error_callback(
        self,
        callback: Callable[[str], None]
    ) -> None:
        """
        设置错误回调函数

        Args:
            callback: 回调函数，接收错误信息
        """
        self._error_callback = callback

    def extract_frame(self) -> Optional[np.ndarray]:
        """
        提取单帧（同步接口）

        Returns:
            提取的帧，失败返回None
        """
        if not self._cap or not self._cap.isOpened():
            if not self._init_capture():
                return None

        ret, frame = self._cap.read()

        if not ret:
            # 本地视频可能需要循环播放
            if self.source_type == "local" and self._loop_local_video:
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ret, frame = self._cap.read()

            if not ret:
                logger.warning(
                    f"[StreamParser] 读取帧失败: source_id={self.source_id}"
                )
                return None

        # 预处理帧
        processed_frame = self.frame_processor.process(frame)

        return processed_frame

    def get_frame_preview(self) -> Optional[Dict[str, Any]]:
        """
        获取帧预览（Base64格式）

        Returns:
            包含Base64编码帧的字典
        """
        frame = self.extract_frame()
        if frame is None:
            return None

        # 编码为Base64
        base64_frame = self.frame_processor.encode_to_base64(frame)

        return {
            "source_id": self.source_id,
            "frame": base64_frame,
            "timestamp": datetime.now().isoformat(),
            "frame_index": self._frame_index
        }

    def _validate_source(self) -> bool:
        """
        校验视频源有效性

        Returns:
            是否有效
        """
        if self.source_type == "local":
            if not os.path.exists(self.source_url):
                logger.error(
                    f"[StreamParser] 本地视频文件不存在: source_id={self.source_id}, "
                    f"path={self.source_url}"
                )
                return False

            path = Path(self.source_url)
            if path.suffix.lower() not in VIDEO_EXTENSIONS:
                logger.error(
                    f"[StreamParser] 不支持的视频格式: source_id={self.source_id}, "
                    f"format={path.suffix}"
                )
                return False

        return True

    def _init_capture(self) -> bool:
        """
        初始化视频捕获对象

        Returns:
            是否初始化成功
        """
        try:
            # 释放旧资源
            if self._cap is not None:
                self._cap.release()

            # 创建新的视频捕获对象
            self._cap = cv2.VideoCapture(self.source_url)

            if not self._cap.isOpened():
                logger.error(
                    f"[StreamParser] 打开视频源失败: source_id={self.source_id}, "
                    f"url={self.source_url}"
                )
                return False

            # 设置提取参数
            self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
            self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)

            # 网络流设置超时
            if self.source_type in ["rtsp", "http_flv"]:
                self._cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, STREAM_TIMEOUT * 1000)

            logger.debug(
                f"[StreamParser] 视频捕获初始化成功: source_id={self.source_id}"
            )

            return True

        except Exception as e:
            logger.error(
                f"[StreamParser] 视频捕获初始化异常: source_id={self.source_id}, "
                f"error={str(e)}"
            )
            return False

    def _parse_loop(self) -> None:
        """
        帧提取主循环
        """
        while self._is_parsing:
            try:
                # 检查是否暂停
                if self._is_paused:
                    time.sleep(0.1)
                    continue

                # 帧率控制
                current_time = time.time()
                elapsed = current_time - self._last_frame_time

                if elapsed < self._frame_interval:
                    sleep_time = self._frame_interval - elapsed
                    time.sleep(sleep_time)

                # 提取帧
                ret, frame = self._cap.read()

                if not ret:
                    # 尝试重连或循环
                    if self.source_type == "local":
                        if self._loop_local_video:
                            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                            continue
                    else:
                        # 网络流断连，尝试重连
                        if not self._try_reconnect():
                            break
                        continue

                # 预处理帧
                processed_frame = self.frame_processor.process(frame)

                # 更新帧索引和时间
                self._frame_index += 1
                self._last_frame_time = time.time()

                # 构建帧数据
                frame_data = FrameData(
                    frame=processed_frame,
                    source_id=self.source_id,
                    timestamp=datetime.now(),
                    frame_index=self._frame_index
                )

                # 调用回调
                if self._frame_callback:
                    self._frame_callback(frame_data)

            except Exception as e:
                logger.error(
                    f"[StreamParser] 帧提取异常: source_id={self.source_id}, "
                    f"error={str(e)}"
                )

                if self._error_callback:
                    self._error_callback(str(e))

                # 网络流异常时尝试重连
                if self.source_type in ["rtsp", "http_flv"]:
                    if not self._try_reconnect():
                        break
                else:
                    break

    def _try_reconnect(self) -> bool:
        """
        尝试重连视频流

        Returns:
            是否重连成功
        """
        self._reconnect_attempts += 1

        if self._reconnect_attempts > STREAM_MAX_RECONNECT_ATTEMPTS:
            logger.error(
                f"[StreamParser] 达到最大重连次数，停止重连: "
                f"source_id={self.source_id}, max_attempts={STREAM_MAX_RECONNECT_ATTEMPTS}"
            )

            if self._error_callback:
                self._error_callback(
                    f"视频流重连失败，已达到最大次数: {STREAM_MAX_RECONNECT_ATTEMPTS}"
                )

            return False

        logger.warning(
            f"[StreamParser] 视频流断开，尝试重连: "
            f"source_id={self.source_id}, attempt={self._reconnect_attempts}/{STREAM_MAX_RECONNECT_ATTEMPTS}"
        )

        # 等待重连间隔
        time.sleep(STREAM_RECONNECT_INTERVAL)

        # 尝试重新初始化
        if self._init_capture():
            logger.info(
                f"[StreamParser] 视频流重连成功: source_id={self.source_id}, "
                f"attempt={self._reconnect_attempts}"
            )
            self._reconnect_attempts = 0
            return True

        return False

    def get_stream_info(self) -> Dict[str, Any]:
        """
        获取视频流信息

        Returns:
            视频流信息字典
        """
        info = {
            "source_id": self.source_id,
            "source_type": self.source_type,
            "source_url": self.source_url,
            "is_parsing": self._is_parsing,
            "is_paused": self._is_paused,
            "frame_rate": self.frame_rate,
            "reconnect_attempts": self._reconnect_attempts
        }

        if self._cap and self._cap.isOpened():
            info["fps"] = self._cap.get(cv2.CAP_PROP_FPS)
            info["width"] = self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)
            info["height"] = self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
            info["frame_count"] = self._cap.get(cv2.CAP_PROP_FRAME_COUNT)
            info["frame_index"] = self._frame_index

        return info


class StreamParserFactory:
    """
    视频流解析器工厂
    用于批量管理视频流
    """

    def __init__(self, frame_processor: Optional[FrameProcessor] = None):
        """
        初始化工厂

        Args:
            frame_processor: 帧预处理器
        """
        self.frame_processor = frame_processor or FrameProcessor()
        self._parsers: Dict[str, StreamParser] = {}

    def create_parser(
        self,
        source_id: str,
        source_type: str,
        source_url: str,
        frame_rate: int = FRAME_RATE
    ) -> StreamParser:
        """
        创建视频流解析器

        Args:
            source_id: 视频源ID
            source_type: 视频源类型
            source_url: 视频地址
            frame_rate: 帧率

        Returns:
            视频流解析器对象
        """
        parser = StreamParser(
            source_id=source_id,
            source_type=source_type,
            source_url=source_url,
            frame_rate=frame_rate,
            frame_processor=self.frame_processor
        )

        self._parsers[source_id] = parser

        logger.debug(
            f"[StreamParserFactory] 创建解析器: source_id={source_id}"
        )

        return parser

    def get_parser(self, source_id: str) -> Optional[StreamParser]:
        """
        获取解析器

        Args:
            source_id: 视频源ID

        Returns:
            解析器对象，不存在返回None
        """
        return self._parsers.get(source_id)

    def remove_parser(self, source_id: str) -> bool:
        """
        移除解析器

        Args:
            source_id: 视频源ID

        Returns:
            是否移除成功
        """
        parser = self._parsers.get(source_id)
        if parser:
            parser.stop()
            del self._parsers[source_id]
            logger.debug(f"[StreamParserFactory] 移除解析器: source_id={source_id}")
            return True

        return False

    def get_all_parsers(self) -> Dict[str, StreamParser]:
        """
        获取所有解析器

        Returns:
            解析器字典
        """
        return self._parsers.copy()

    def stop_all(self) -> None:
        """
        停止所有解析器
        """
        for source_id, parser in self._parsers.items():
            parser.stop()

        self._parsers.clear()

        logger.info("[StreamParserFactory] 已停止所有视频流解析器")

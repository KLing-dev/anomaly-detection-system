"""
视频源管理模块
提供视频源的增删改查、启用/禁用等功能
支持本地视频文件（MP4/AVI）和网络流（RTSP/HTTP-FLV）
"""

import os
from typing import List, Optional, Dict, Any
from pathlib import Path
from datetime import datetime

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from loguru import logger

from db.models import VideoSource
from config.video_config import VIDEO_EXTENSIONS


class VideoSourceManager:
    """
    视频源管理器
    负责视频源的CRUD操作和状态管理
    """

    def __init__(self, db_session: Session):
        """
        初始化视频源管理器

        Args:
            db_session: 数据库会话
        """
        self.db = db_session

    def add_source(
        self,
        source_id: str,
        source_name: str,
        source_type: str,
        source_url: str,
        region_config: Optional[Dict[str, Any]] = None,
        is_enabled: bool = True
    ) -> VideoSource:
        """
        添加视频源

        Args:
            source_id: 视频源唯一标识ID
            source_name: 视频源名称
            source_type: 视频源类型（local/rtsp/http_flv）
            source_url: 视频地址或本地文件路径
            region_config: 区域配置（可选）
            is_enabled: 是否启用（默认True）

        Returns:
            创建的视频源对象

        Raises:
            ValueError: 参数校验失败
            IntegrityError: source_id已存在
        """
        # 参数校验
        if not source_id or not source_name or not source_url:
            raise ValueError("source_id、source_name、source_url不能为空")

        valid_types = ["local", "rtsp", "http_flv"]
        if source_type not in valid_types:
            raise ValueError(f"source_type必须是{valid_types}之一")

        # 本地视频需校验文件存在性
        if source_type == "local":
            if not os.path.exists(source_url):
                raise FileNotFoundError(f"本地视频文件不存在: {source_url}")
            if not self._is_valid_video_file(source_url):
                raise ValueError(f"不支持的视频格式，支持格式: {VIDEO_EXTENSIONS}")

        # 创建视频源
        video_source = VideoSource(
            source_id=source_id,
            source_name=source_name,
            source_type=source_type,
            source_url=source_url,
            region_config=region_config,
            is_enabled=is_enabled,
            create_time=datetime.now()
        )

        self.db.add(video_source)
        self.db.commit()
        self.db.refresh(video_source)

        logger.info(
            f"[VideoSourceManager] 添加视频源成功: source_id={source_id}, "
            f"source_name={source_name}, source_type={source_type}"
        )

        return video_source

    def get_source(self, source_id: str) -> Optional[VideoSource]:
        """
        根据source_id获取视频源

        Args:
            source_id: 视频源唯一标识ID

        Returns:
            视频源对象，不存在返回None
        """
        return self.db.query(VideoSource).filter(
            VideoSource.source_id == source_id
        ).first()

    def get_all_sources(
        self,
        source_type: Optional[str] = None,
        is_enabled: Optional[bool] = None
    ) -> List[VideoSource]:
        """
        获取所有视频源

        Args:
            source_type: 过滤条件-视频源类型（可选）
            is_enabled: 过滤条件-是否启用（可选）

        Returns:
            视频源列表
        """
        query = self.db.query(VideoSource)

        if source_type is not None:
            query = query.filter(VideoSource.source_type == source_type)

        if is_enabled is not None:
            query = query.filter(VideoSource.is_enabled == is_enabled)

        return query.order_by(VideoSource.create_time.desc()).all()

    def get_enabled_sources(self) -> List[VideoSource]:
        """
        获取所有已启用的视频源

        Returns:
            已启用的视频源列表
        """
        return self.get_all_sources(is_enabled=True)

    def update_source(
        self,
        source_id: str,
        source_name: Optional[str] = None,
        source_url: Optional[str] = None,
        region_config: Optional[Dict[str, Any]] = None,
        is_enabled: Optional[bool] = None
    ) -> Optional[VideoSource]:
        """
        更新视频源信息

        Args:
            source_id: 视频源唯一标识ID
            source_name: 视频源名称（可选）
            source_url: 视频地址（可选）
            region_config: 区域配置（可选）
            is_enabled: 是否启用（可选）

        Returns:
            更新后的视频源对象，不存在返回None
        """
        video_source = self.get_source(source_id)
        if not video_source:
            logger.warning(f"[VideoSourceManager] 视频源不存在: source_id={source_id}")
            return None

        # 更新字段
        if source_name is not None:
            video_source.source_name = source_name

        if source_url is not None:
            # 本地视频需校验文件存在性
            if video_source.source_type == "local":
                if not os.path.exists(source_url):
                    raise FileNotFoundError(f"本地视频文件不存在: {source_url}")
            video_source.source_url = source_url

        if region_config is not None:
            video_source.region_config = region_config

        if is_enabled is not None:
            video_source.is_enabled = is_enabled

        self.db.commit()
        self.db.refresh(video_source)

        logger.info(f"[VideoSourceManager] 更新视频源成功: source_id={source_id}")

        return video_source

    def delete_source(self, source_id: str) -> bool:
        """
        删除视频源

        Args:
            source_id: 视频源唯一标识ID

        Returns:
            是否删除成功
        """
        video_source = self.get_source(source_id)
        if not video_source:
            logger.warning(f"[VideoSourceManager] 视频源不存在: source_id={source_id}")
            return False

        self.db.delete(video_source)
        self.db.commit()

        logger.info(f"[VideoSourceManager] 删除视频源成功: source_id={source_id}")

        return True

    def enable_source(self, source_id: str) -> Optional[VideoSource]:
        """
        启用视频源

        Args:
            source_id: 视频源唯一标识ID

        Returns:
            更新后的视频源对象
        """
        return self.update_source(source_id, is_enabled=True)

    def disable_source(self, source_id: str) -> Optional[VideoSource]:
        """
        禁用视频源

        Args:
            source_id: 视频源唯一标识ID

        Returns:
            更新后的视频源对象
        """
        return self.update_source(source_id, is_enabled=False)

    def _is_valid_video_file(self, file_path: str) -> bool:
        """
        检查是否为有效的视频文件

        Args:
            file_path: 文件路径

        Returns:
            是否有效
        """
        path = Path(file_path)
        return path.suffix.lower() in VIDEO_EXTENSIONS

    def validate_source_url(self, source_id: str) -> Dict[str, Any]:
        """
        校验视频源URL的有效性

        Args:
            source_id: 视频源唯一标识ID

        Returns:
            校验结果字典
        """
        video_source = self.get_source(source_id)
        if not video_source:
            return {
                "valid": False,
                "message": f"视频源不存在: {source_id}"
            }

        source_type = video_source.source_type
        source_url = video_source.source_url

        if source_type == "local":
            if not os.path.exists(source_url):
                return {
                    "valid": False,
                    "message": f"本地视频文件不存在: {source_url}"
                }
            if not self._is_valid_video_file(source_url):
                return {
                    "valid": False,
                    "message": f"不支持的视频格式: {source_url}"
                }
            return {
                "valid": True,
                "message": "本地视频文件有效"
            }

        # 网络流（RTSP/HTTP-FLV）只做基础格式校验
        if source_type in ["rtsp", "http_flv"]:
            if not source_url.startswith(("rtsp://", "http://", "https://")):
                return {
                    "valid": False,
                    "message": f"无效的网络流地址: {source_url}"
                }
            return {
                "valid": True,
                "message": f"{source_type}网络流地址格式有效"
            }

        return {
            "valid": False,
            "message": f"未知的视频源类型: {source_type}"
        }

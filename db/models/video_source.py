"""
视频源表模型
存储监控视频源配置信息，支持本地视频、RTSP流、HTTP-FLV流
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, JSON, Boolean, Index
from db import Base


class VideoSource(Base):
    """
    视频源表模型
    用于存储视频监控源配置信息
    """
    __tablename__ = "t_video_source"

    # 主键
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")

    # 视频源ID（唯一索引）
    source_id = Column(
        String(32),
        unique=True,
        nullable=False,
        comment="视频源唯一标识ID"
    )

    # 视频源名称
    source_name = Column(
        String(100),
        nullable=False,
        comment="视频源名称"
    )

    # 视频类型：local-本地视频、rtsp-RTSP流、http_flv-HTTP-FLV流
    source_type = Column(
        String(20),
        nullable=False,
        comment="视频源类型"
    )

    # 视频地址
    source_url = Column(
        String(500),
        nullable=False,
        comment="视频流地址或本地文件路径"
    )

    # 区域配置（JSON格式，存储检测区域坐标等）
    region_config = Column(
        JSON,
        nullable=True,
        comment="区域配置JSON"
    )

    # 是否启用
    is_enabled = Column(
        Boolean,
        default=True,
        nullable=False,
        comment="是否启用该视频源"
    )

    # 创建时间
    create_time = Column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="记录创建时间"
    )

    # 索引：按视频类型查询
    __table_args__ = (
        Index("idx_source_type", "source_type"),
        Index("idx_is_enabled", "is_enabled"),
    )

    def __repr__(self):
        return (
            f"<VideoSource(id={self.id}, source_id={self.source_id}, "
            f"source_name={self.source_name}, source_type={self.source_type})>"
        )

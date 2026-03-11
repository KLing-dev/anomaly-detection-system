"""
告警表模型
记录各类异常行为告警信息，包含横幅识别、离岗识别、徘徊识别、聚集识别
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Float, Index
from db import Base


class Alarm(Base):
    """
    告警表模型
    用于存储所有异常行为告警记录
    """
    __tablename__ = "t_alarm"

    # 主键
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")

    # 告警时间
    alarm_time = Column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="告警时间"
    )

    # 事件ID（唯一索引，用于去重和追溯）
    event_id = Column(
        String(64),
        unique=True,
        nullable=False,
        comment="事件唯一标识ID"
    )

    # 告警类型：banner-横幅识别、absent-离岗识别、loitering-徘徊识别、gathering-聚集识别
    alarm_type = Column(
        String(20),
        nullable=False,
        comment="告警类型"
    )

    # 告警内容描述
    content = Column(
        String(500),
        nullable=False,
        comment="告警内容描述"
    )

    # 视频源ID（索引，用于快速查询某视频源的告警）
    source_id = Column(
        String(32),
        nullable=False,
        index=True,
        comment="视频源ID"
    )

    # 队列名称（记录告警所属分模块队列）
    queue_name = Column(
        String(50),
        nullable=False,
        comment="所属分模块队列名称"
    )

    # 消息ID（用于消息追溯）
    message_id = Column(
        String(64),
        nullable=True,
        comment="RabbitMQ消息ID"
    )

    # 置信度（横幅识别用，0-1之间）
    confidence = Column(
        Float,
        nullable=True,
        comment="识别置信度"
    )

    # 状态：active-活跃/未处理、resolved-已处理
    status = Column(
        String(20),
        default="active",
        nullable=False,
        comment="告警状态"
    )

    # 创建时间
    create_time = Column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="记录创建时间"
    )

    # 复合索引：按视频源ID和告警时间查询
    __table_args__ = (
        Index("idx_source_alarm_time", "source_id", "alarm_time"),
        Index("idx_alarm_type_status", "alarm_type", "status"),
    )

    def __repr__(self):
        return (
            f"<Alarm(id={self.id}, event_id={self.event_id}, "
            f"alarm_type={self.alarm_type}, source_id={self.source_id})>"
        )

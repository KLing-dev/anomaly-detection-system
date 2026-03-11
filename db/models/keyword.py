"""
违规词库模型
存储横幅识别等场景中需要检测的违规关键词
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Index
from db import Base


class Keyword(Base):
    """
    违规词库表模型
    用于存储需要检测的违规关键词
    """
    __tablename__ = "t_keyword"

    # 主键
    id = Column(Integer, primary_key=True, autoincrement=True, comment="主键ID")

    # 违规关键词
    keyword = Column(
        String(100),
        nullable=False,
        comment="违规关键词"
    )

    # 关键词类型：banner-横幅、politics-政治敏感、advertisement-广告
    keyword_type = Column(
        String(20),
        nullable=False,
        index=True,
        comment="关键词类型"
    )

    # 创建时间
    create_time = Column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="记录创建时间"
    )

    # 索引：按关键词类型查询
    __table_args__ = (
        Index("idx_keyword_type", "keyword_type"),
    )

    def __repr__(self):
        return f"<Keyword(id={self.id}, keyword={self.keyword}, keyword_type={self.keyword_type})>"

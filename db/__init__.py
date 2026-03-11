"""
数据库包初始化
提供数据库连接、会话管理功能
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from config.db_config import (
    DATABASE_URL,
    DB_POOL_SIZE,
    DB_MAX_OVERFLOW,
    DB_POOL_RECYCLE,
    DB_POOL_PRE_PING,
    DB_AUTOCOMMIT,
    DB_AUToflush,
)

# 创建数据库引擎
engine = create_engine(
    DATABASE_URL,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_recycle=DB_POOL_RECYCLE,
    pool_pre_ping=DB_POOL_PRE_PING,
    echo=False
)

# 创建会话工厂
SessionLocal = sessionmaker(
    autocommit=DB_AUTOCOMMIT,
    autoflush=DB_AUToflush,
    bind=engine
)

# 创建声明基类
Base = declarative_base()


def get_db():
    """
    获取数据库会话
    用于FastAPI依赖注入
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

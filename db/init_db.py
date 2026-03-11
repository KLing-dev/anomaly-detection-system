"""
数据库初始化脚本
创建anomaly_detection数据库、所有表，并插入测试数据
"""

import sys
from datetime import datetime
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.exc import SQLAlchemyError

# 添加项目根目录到路径
sys.path.insert(0, "f:/data/Projects/graduate/Codes")

from config.db_config import DATABASE_URL
from db import Base
from db.models import Alarm, Keyword, VideoSource

# 数据库配置
DB_HOST = "localhost"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = "root"
DB_NAME = "anomaly_detection"


def create_database_if_not_exists():
    """
    创建数据库（如果不存在）
    异常处理：库已存在时跳过
    """
    # 连接到MySQL服务器（不指定数据库）
    base_url = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}"
    engine = create_engine(base_url, charset="utf8mb4")

    try:
        with engine.connect() as conn:
            # 检查数据库是否存在
            result = conn.execute(
                text(f"SHOW DATABASES LIKE '{DB_NAME}'")
            )
            if not result.fetchone():
                # 创建数据库
                conn.execute(text(f"CREATE DATABASE {DB_NAME} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
                print(f"[INFO] 数据库 {DB_NAME} 创建成功")
            else:
                print(f"[INFO] 数据库 {DB_NAME} 已存在，跳过创建")
    except SQLAlchemyError as e:
        print(f"[ERROR] 创建数据库失败: {e}")
        raise
    finally:
        engine.dispose()


def create_all_tables():
    """
    创建所有表
    """
    engine = create_engine(DATABASE_URL, charset="utf8mb4")

    try:
        # 创建所有表
        Base.metadata.create_all(bind=engine)
        print("[INFO] 所有表创建成功")

        # 检查表是否存在
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        print(f"[INFO] 当前数据库中的表: {tables}")

    except SQLAlchemyError as e:
        print(f"[ERROR] 创建表失败: {e}")
        raise
    finally:
        engine.dispose()


def insert_test_data():
    """
    插入测试数据
    包括视频源和违规词库
    """
    from sqlalchemy.orm import sessionmaker

    engine = create_engine(DATABASE_URL, charset="utf8mb4")
    Session = sessionmaker(bind=engine)
    session = Session()

    try:
        # 检查是否已有数据
        if session.query(VideoSource).first() is not None:
            print("[INFO] 视频源表已有数据，跳过插入")
        else:
            # 插入视频源测试数据
            video_sources = [
                VideoSource(
                    source_id="video_001",
                    source_name="公司大门监控",
                    source_type="rtsp",
                    source_url="rtsp://192.168.1.100:554/stream1",
                    region_config={"x": 100, "y": 100, "width": 500, "height": 300},
                    is_enabled=True
                ),
                VideoSource(
                    source_id="video_002",
                    source_name="车间监控A",
                    source_type="rtsp",
                    source_url="rtsp://192.168.1.101:554/stream1",
                    region_config={"x": 0, "y": 0, "width": 800, "height": 600},
                    is_enabled=True
                ),
                VideoSource(
                    source_id="video_003",
                    source_name="测试本地视频",
                    source_type="local",
                    source_url="videos/test_video.mp4",
                    region_config={"x": 50, "y": 50, "width": 400, "height": 400},
                    is_enabled=True
                ),
                VideoSource(
                    source_id="video_004",
                    source_name="FLV流测试",
                    source_type="http_flv",
                    source_url="http://192.168.1.200:8080/live/stream.flv",
                    region_config={"x": 0, "y": 0, "width": 1920, "height": 1080},
                    is_enabled=False
                ),
            ]
            session.bulk_save_objects(video_sources)
            print(f"[INFO] 插入 {len(video_sources)} 条视频源测试数据")

        # 检查违规词库是否已有数据
        if session.query(Keyword).first() is not None:
            print("[INFO] 违规词库表已有数据，跳过插入")
        else:
            # 插入违规词库测试数据
            keywords = [
                Keyword(keyword="广告", keyword_type="banner"),
                Keyword(keyword="促销", keyword_type="banner"),
                Keyword(keyword="特价", keyword_type="banner"),
                Keyword(keyword="打折", keyword_type="banner"),
                Keyword(keyword="招聘", keyword_type="banner"),
                Keyword(keyword="政治敏感词1", keyword_type="politics"),
                Keyword(keyword="政治敏感词2", keyword_type="politics"),
                Keyword(keyword="违规广告", keyword_type="advertisement"),
                Keyword(keyword="虚假宣传", keyword_type="advertisement"),
            ]
            session.bulk_save_objects(keywords)
            print(f"[INFO] 插入 {len(keywords)} 条违规词库测试数据")

        session.commit()
        print("[INFO] 测试数据插入成功")

    except SQLAlchemyError as e:
        session.rollback()
        print(f"[ERROR] 插入测试数据失败: {e}")
        raise
    finally:
        session.dispose()
        engine.dispose()


def init_db():
    """
    主函数：初始化数据库
    """
    print("=" * 50)
    print("开始初始化数据库...")
    print("=" * 50)

    try:
        # 1. 创建数据库
        print("\n[STEP 1/3] 创建数据库...")
        create_database_if_not_exists()

        # 2. 创建表
        print("\n[STEP 2/3] 创建数据表...")
        create_all_tables()

        # 3. 插入测试数据
        print("\n[STEP 3/3] 插入测试数据...")
        insert_test_data()

        print("\n" + "=" * 50)
        print("数据库初始化完成！")
        print("=" * 50)

    except Exception as e:
        print(f"\n[ERROR] 数据库初始化失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    init_db()

"""
数据备份脚本
支持全量备份和增量备份，导出为SQL文件
"""

import os
import sys
from datetime import datetime
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, "f:/data/Projects/graduate/Codes")

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from config.db_config import DATABASE_URL
from db.models import Alarm, Keyword, VideoSource

# 备份配置
BACKUP_DIR = "backups"
DB_HOST = "localhost"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = "root"
DB_NAME = "anomaly_detection"


def ensure_backup_dir():
    """
    确保备份目录存在
    """
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
        print(f"[INFO] 创建备份目录: {BACKUP_DIR}")


def generate_backup_filename(backup_type="full"):
    """
    生成备份文件名
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{DB_NAME}_{backup_type}_{timestamp}.sql"


def backup_table_data(session, table_name, output_file):
    """
    备份单个表的数据
    """
    # 获取表的所有数据
    if table_name == "t_alarm":
        records = session.query(Alarm).all()
    elif table_name == "t_keyword":
        records = session.query(Keyword).all()
    elif table_name == "t_video_source":
        records = session.query(VideoSource).all()
    else:
        return 0

    count = 0
    for record in records:
        if table_name == "t_alarm":
            sql = (
                f"INSERT INTO {table_name} "
                f"(id, alarm_time, event_id, alarm_type, content, source_id, "
                f"queue_name, message_id, confidence, status, create_time) "
                f"VALUES ({record.id}, "
                f"'{record.alarm_time.strftime('%Y-%m-%d %H:%M:%S')}'"
                f", '{record.event_id}', '{record.alarm_type}', "
                f"'{record.content}', '{record.source_id}', "
                f"'{record.queue_name}', "
                f"'{record.message_id if record.message_id else ''}', "
                f"{record.confidence if record.confidence else 'NULL'}, "
                f"'{record.status}', "
                f"'{record.create_time.strftime('%Y-%m-%d %H:%M:%S')}');\n"
            )
        elif table_name == "t_keyword":
            sql = (
                f"INSERT INTO {table_name} "
                f"(id, keyword, keyword_type, create_time) "
                f"VALUES ({record.id}, '{record.keyword}', "
                f"'{record.keyword_type}', "
                f"'{record.create_time.strftime('%Y-%m-%d %H:%M:%S')}');\n"
            )
        elif table_name == "t_video_source":
            region_config = (
                str(record.region_config)
                .replace("'", "\\'")
                .replace("None", "null")
            )
            is_enabled = 1 if record.is_enabled else 0
            sql = (
                f"INSERT INTO {table_name} "
                f"(id, source_id, source_name, source_type, source_url, "
                f"region_config, is_enabled, create_time) "
                f"VALUES ({record.id}, '{record.source_id}', "
                f"'{record.source_name}', '{record.source_type}', "
                f"'{record.source_url}', '{region_config}', "
                f"{is_enabled}, "
                f"'{record.create_time.strftime('%Y-%m-%d %H:%M:%S')}');\n"
            )

        output_file.write(sql)
        count += 1

    return count


def backup_database(backup_type="full"):
    """
    备份数据库
    backup_type: full-全量备份, incremental-增量备份
    """
    ensure_backup_dir()

    # 创建SQLAlchemy引擎
    engine = create_engine(DATABASE_URL, charset="utf8mb4")
    Session = sessionmaker(bind=engine)
    session = Session()

    backup_file = os.path.join(BACKUP_DIR, generate_backup_filename(backup_type))

    try:
        with open(backup_file, "w", encoding="utf-8") as f:
            # 写入备份文件头部
            f.write(f"-- Database: {DB_NAME}\n")
            f.write(f"-- Backup Type: {backup_type}\n")
            f.write(f"-- Backup Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"-- Host: {DB_HOST}:{DB_PORT}\n")
            f.write("--\n\n")

            if backup_type == "full":
                # 全量备份：备份所有表
                tables = ["t_alarm", "t_keyword", "t_video_source"]

                for table in tables:
                    f.write(f"-- Table: {table}\n")
                    f.write(f"SET FOREIGN_KEY_CHECKS=0;\n")
                    count = backup_table_data(session, table, f)
                    f.write(f"SET FOREIGN_KEY_CHECKS=1;\n")
                    print(f"[INFO] 备份表 {table}: {count} 条记录")
            else:
                # 增量备份：只备份最近24小时的告警数据
                from datetime import timedelta

                yesterday = datetime.now() - timedelta(days=1)
                recent_alarms = (
                    session.query(Alarm)
                    .filter(Alarm.create_time >= yesterday)
                    .all()
                )

                f.write("-- Table: t_alarm (incremental backup - last 24 hours)\n")
                f.write("SET FOREIGN_KEY_CHECKS=0;\n")
                for record in recent_alarms:
                    sql = (
                        f"INSERT INTO t_alarm "
                        f"(id, alarm_time, event_id, alarm_type, content, source_id, "
                        f"queue_name, message_id, confidence, status, create_time) "
                        f"VALUES ({record.id}, "
                        f"'{record.alarm_time.strftime('%Y-%m-%d %H:%M:%S')}'"
                        f", '{record.event_id}', '{record.alarm_type}', "
                        f"'{record.content}', '{record.source_id}', "
                        f"'{record.queue_name}', "
                        f"'{record.message_id if record.message_id else ''}', "
                        f"{record.confidence if record.confidence else 'NULL'}, "
                        f"'{record.status}', "
                        f"'{record.create_time.strftime('%Y-%m-%d %H:%M:%S')}');\n"
                    )
                    f.write(sql)
                f.write("SET FOREIGN_KEY_CHECKS=1;\n")
                print(f"[INFO] 增量备份告警表: {len(recent_alarms)} 条记录")

        print(f"[INFO] 备份完成: {backup_file}")
        return backup_file

    except Exception as e:
        print(f"[ERROR] 备份失败: {e}")
        raise
    finally:
        session.dispose()
        engine.dispose()


def restore_database(backup_file):
    """
    从备份文件恢复数据库
    """
    if not os.path.exists(backup_file):
        print(f"[ERROR] 备份文件不存在: {backup_file}")
        return False

    engine = create_engine(DATABASE_URL, charset="utf8mb4")

    try:
        with open(backup_file, "r", encoding="utf-8") as f:
            sql_content = f.read()

        with engine.connect() as conn:
            # 执行SQL（注意：这会清除现有数据）
            for statement in sql_content.split(";"):
                if statement.strip():
                    conn.execute(text(statement))
            conn.commit()

        print(f"[INFO] 数据库恢复成功: {backup_file}")
        return True

    except Exception as e:
        print(f"[ERROR] 恢复失败: {e}")
        return False
    finally:
        engine.dispose()


def list_backups():
    """
    列出所有备份文件
    """
    if not os.path.exists(BACKUP_DIR):
        print("[INFO] 备份目录不存在")
        return []

    backup_files = [
        f for f in os.listdir(BACKUP_DIR)
        if f.endswith(".sql")
    ]
    backup_files.sort(reverse=True)

    print(f"\n[INFO] 备份文件列表 ({BACKUP_DIR}):")
    for i, bf in enumerate(backup_files, 1):
        file_path = os.path.join(BACKUP_DIR, bf)
        file_size = os.path.getsize(file_path)
        file_time = datetime.fromtimestamp(os.path.getmtime(file_path))
        print(f"  {i}. {bf} ({file_size} bytes, {file_time.strftime('%Y-%m-%d %H:%M:%S')})")

    return backup_files


def main():
    """
    主函数
    """
    import argparse

    parser = argparse.ArgumentParser(description="数据库备份工具")
    parser.add_argument(
        "action",
        choices=["backup", "restore", "list"],
        help="操作类型: backup-备份, restore-恢复, list-列出备份"
    )
    parser.add_argument(
        "--type",
        choices=["full", "incremental"],
        default="full",
        help="备份类型: full-全量, incremental-增量 (仅backup时有效)"
    )
    parser.add_argument(
        "--file",
        help="备份文件名 (仅restore时使用)"
    )

    args = parser.parse_args()

    if args.action == "backup":
        backup_database(backup_type=args.type)
    elif args.action == "restore":
        if not args.file:
            print("[ERROR] 恢复操作需要指定 --file 参数")
            sys.exit(1)
        restore_database(args.file)
    elif args.action == "list":
        list_backups()


if __name__ == "__main__":
    main()

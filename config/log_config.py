"""
日志配置文件
使用loguru管理日志，按天轮转，保留7天
"""
import sys
from pathlib import Path
from loguru import logger

# 日志目录
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

# 日志轮转配置
LOG_ROTATION = "1 day"  # 每天轮转
LOG_RETENTION = "7 days"  # 保留7天
LOG_COMPRESSION = "zip"  # 压缩历史日志

# 日志格式：时间|级别|模块名|函数名|内容
LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan> | "
    "<level>{message}</level>"
)


def init_log_config():
    """
    初始化日志配置
    配置控制台输出和文件输出
    """
    # 移除默认处理器
    logger.remove()

    # 控制台输出（DEBUG级别以上）
    logger.add(
        sys.stderr,
        format=LOG_FORMAT,
        level="DEBUG",
        colorize=True,
    )

    # 文件输出 - 全部日志
    logger.add(
        LOG_DIR / "abnormal_detection_{time:YYYY-MM-DD}.log",
        format=LOG_FORMAT,
        level="DEBUG",
        rotation=LOG_ROTATION,
        retention=LOG_RETENTION,
        compression=LOG_COMPRESSION,
        encoding="utf-8",
    )

    # 文件输出 - 错误日志单独记录
    logger.add(
        LOG_DIR / "error_{time:YYYY-MM-DD}.log",
        format=LOG_FORMAT,
        level="ERROR",
        rotation=LOG_ROTATION,
        retention=LOG_RETENTION,
        compression=LOG_COMPRESSION,
        encoding="utf-8",
    )

    return logger


# 初始化日志配置
log = init_log_config()

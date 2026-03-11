"""
数据库配置文件
定义数据库连接URL、连接池参数等
"""

import os

# 数据库连接配置
# 开发环境使用MySQL，生产环境可通过环境变量覆盖
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "mysql+pymysql://root:root@localhost:3306/anomaly_detection?charset=utf8mb4"
)

# 连接池配置
DB_POOL_SIZE = 10  # 连接池大小
DB_MAX_OVERFLOW = 20  # 最大溢出连接数
DB_POOL_RECYCLE = 3600  # 连接回收时间（秒）
DB_POOL_PRE_PING = True  # 使用前检查连接

# 事务配置
DB_AUTOCOMMIT = False
DB_AUToflush = False

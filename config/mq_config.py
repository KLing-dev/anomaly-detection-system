"""
RabbitMQ分模块队列配置
定义4个告警队列：横幅违规、人员离岗、人员徘徊、人员聚集
所有队列均配置持久化
"""
from enum import Enum


class AlarmQueue(str, Enum):
    """告警队列枚举"""

    # 横幅违规告警队列
    WARNING_BANNER = "warning_banner"
    # 人员离岗告警队列
    WARNING_ABSENT = "warning_absent"
    # 人员徘徊告警队列
    WARNING_LOITERING = "warning_loitering"
    # 人员聚集告警队列
    WARNING_GATHERING = "warning_gathering"


# 队列配置常量
QUEUE_DURABLE = True  # 队列持久化
MESSAGE_DELIVERY_MODE = 2  # 消息持久化

# 所有告警队列列表
ALL_ALARM_QUEUES = [
    AlarmQueue.WARNING_BANNER,
    AlarmQueue.WARNING_ABSENT,
    AlarmQueue.WARNING_LOITERING,
    AlarmQueue.WARNING_GATHERING,
]

# 队列中文描述
QUEUE_DESCRIPTION = {
    AlarmQueue.WARNING_BANNER: "横幅违规告警",
    AlarmQueue.WARNING_ABSENT: "人员离岗告警",
    AlarmQueue.WARNING_LOITERING: "人员徘徊告警",
    AlarmQueue.WARNING_GATHERING: "人员聚集告警",
}

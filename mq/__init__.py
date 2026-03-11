"""
消息队列模块
提供RabbitMQ分模块队列的生产者和消费者功能
支持4种告警类型：横幅违规、人员离岗、人员徘徊、人员聚集
"""

from mq.producer import MQProducer
from mq.consumer import MQConsumer
from mq.utils import (
    generate_message_id,
    validate_message_format,
    retry_on_failure,
)

__all__ = [
    "MQProducer",
    "MQConsumer",
    "generate_message_id",
    "validate_message_format",
    "retry_on_failure",
]

"""
RabbitMQ消息生产者模块
使用aio-pika异步投递消息到4个分模块队列
支持消息持久化、投递失败重试
"""
import asyncio
import json
from datetime import datetime
from typing import Any, Dict, Optional
from urllib.parse import quote

import aio_pika
from aio_pika import Message, DeliveryMode
from aio_pika.abc import AbstractChannel, AbstractConnection, AbstractQueue
from aio_pika.exceptions import AMQPError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from loguru import logger

from config.mq_config import (
    AlarmQueue,
    QUEUE_DURABLE,
    MESSAGE_DELIVERY_MODE,
    ALL_ALARM_QUEUES,
)
from mq.utils import (
    generate_message_id,
    validate_message_format,
    get_queue_name_by_alarm_type,
)


# RabbitMQ连接配置
RABBITMQ_HOST = "localhost"
RABBITMQ_PORT = 5672
RABBITMQ_USER = "guest"
RABBITMQ_PASSWORD = "guest"
RABBITMQ_VHOST = "/"

# 重试配置
MAX_RETRY_ATTEMPTS = 3
RETRY_WAIT_MIN = 1  # 最小等待秒数
RETRY_WAIT_MAX = 10  # 最大等待秒数


def get_rabbitmq_url() -> str:
    """
    构建RabbitMQ连接URL

    Returns:
        str: RabbitMQ连接URL
    """
    return (
        f"amqp://{quote(RABBITMQ_USER)}:{quote(RABBITMQ_PASSWORD)}"
        f"@{RABBITMQ_HOST}:{RABBITMQ_PORT}/{quote(RABBITMQ_VHOST)}"
    )


class MQProducer:
    """
    RabbitMQ消息生产者
    异步投递消息到分模块队列，支持持久化、重试
    """

    def __init__(self):
        """初始化生产者"""
        self._connection: Optional[AbstractConnection] = None
        self._channel: Optional[AbstractChannel] = None
        self._queues: Dict[str, AbstractQueue] = {}
        self._is_connected = False

    async def connect(self) -> None:
        """
        建立RabbitMQ连接并声明队列
        异步操作，禁止阻塞主线程
        """
        try:
            self._connection = await aio_pika.connect_robust(
                get_rabbitmq_url(),
                timeout=30,
            )
            self._channel = await self._connection.channel()

            # 声明所有分模块队列
            for queue_name in ALL_ALARM_QUEUES:
                queue = await self._channel.declare_queue(
                    queue_name.value,
                    durable=QUEUE_DURABLE,
                )
                self._queues[queue_name.value] = queue

            self._is_connected = True
            logger.info(
                f"RabbitMQ生产者连接成功，已声明队列: {[q.value for q in ALL_ALARM_QUEUES]}"
            )

        except AMQPError as e:
            logger.error(f"RabbitMQ连接失败: {e}")
            raise
        except Exception as e:
            logger.error(f"生产者连接异常: {e}")
            raise

    async def close(self) -> None:
        """
        关闭RabbitMQ连接
        """
        try:
            if self._connection and not self._connection.is_closed:
                await self._connection.close()
            self._is_connected = False
            logger.info("RabbitMQ生产者连接已关闭")
        except Exception as e:
            logger.warning(f"关闭生产者连接时发生异常: {e}")

    async def _ensure_connected(self) -> None:
        """
        确保连接可用，必要时重连
        """
        if not self._is_connected or self._connection is None or self._connection.is_closed:
            await self.connect()

    @retry(
        stop=stop_after_attempt(MAX_RETRY_ATTEMPTS),
        wait=wait_exponential(multiplier=1, min=RETRY_WAIT_MIN, max=RETRY_WAIT_MAX),
        retry=retry_if_exception_type((AMQPError, ConnectionError)),
        reraise=True,
    )
    async def publish_message(
        self,
        queue_name: str,
        message: Dict[str, Any],
    ) -> bool:
        """
        发布消息到指定队列

        采用重试机制，投递失败重试最多3次

        Args:
            queue_name: 队列名称
            message: 消息字典

        Returns:
            bool: 投递是否成功
        """
        await self._ensure_connected()

        # 校验消息格式
        if not validate_message_format(message):
            logger.error(
                f"消息格式校验失败，拒绝投递",
                extra={"queue_name": queue_name, "message_id": message.get("message_id")}
            )
            return False

        # 获取队列
        queue = self._queues.get(queue_name)
        if not queue:
            logger.error(
                f"队列不存在: {queue_name}",
                extra={"message_id": message.get("message_id")}
            )
            return False

        # 构建RabbitMQ消息
        message_body = json.dumps(message, ensure_ascii=False).encode("utf-8")
        rabbitmq_message = Message(
            body=message_body,
            delivery_mode=DeliveryMode.PERSISTENT,  # 消息持久化
            content_type="application/json",
            message_id=message.get("message_id", generate_message_id()),
        )

        # 发送消息
        await self._channel.default_exchange.publish(
            rabbitmq_message,
            routing_key=queue.name,
        )

        logger.info(
            f"消息投递成功",
            extra={
                "queue_name": queue_name,
                "message_id": message.get("message_id"),
                "alarm_type": message.get("alarm_type"),
            }
        )
        return True

    async def send_banner_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
        confidence: float,
    ) -> bool:
        """
        发送横幅识别告警消息

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID
            confidence: 识别置信度

        Returns:
            bool: 投递是否成功
        """
        message = {
            "alarm_time": alarm_time.isoformat() if isinstance(alarm_time, datetime)
                else alarm_time,
            "event_id": event_id,
            "alarm_type": "banner",
            "content": content,
            "message_id": generate_message_id(),
            "source_id": source_id,
            "confidence": confidence,  # 横幅消息包含置信度字段
        }

        return await self.publish_message(AlarmQueue.WARNING_BANNER.value, message)

    async def send_absent_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
    ) -> bool:
        """
        发送离岗识别告警消息

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID

        Returns:
            bool: 投递是否成功
        """
        message = {
            "alarm_time": alarm_time.isoformat() if isinstance(alarm_time, datetime)
                else alarm_time,
            "event_id": event_id,
            "alarm_type": "absent",
            "content": content,
            "message_id": generate_message_id(),
            "source_id": source_id,
        }

        return await self.publish_message(AlarmQueue.WARNING_ABSENT.value, message)

    async def send_loitering_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
    ) -> bool:
        """
        发送徘徊识别告警消息

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID

        Returns:
            bool: 投递是否成功
        """
        message = {
            "alarm_time": alarm_time.isoformat() if isinstance(alarm_time, datetime)
                else alarm_time,
            "event_id": event_id,
            "alarm_type": "loitering",
            "content": content,
            "message_id": generate_message_id(),
            "source_id": source_id,
        }

        return await self.publish_message(AlarmQueue.WARNING_LOITERING.value, message)

    async def send_gathering_alarm(
        self,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
    ) -> bool:
        """
        发送聚集识别告警消息

        Args:
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID

        Returns:
            bool: 投递是否成功
        """
        message = {
            "alarm_time": alarm_time.isoformat() if isinstance(alarm_time, datetime)
                else alarm_time,
            "event_id": event_id,
            "alarm_type": "gathering",
            "content": content,
            "message_id": generate_message_id(),
            "source_id": source_id,
        }

        return await self.publish_message(AlarmQueue.WARNING_GATHERING.value, message)

    async def send_alarm_by_type(
        self,
        alarm_type: str,
        alarm_time: datetime,
        event_id: str,
        content: str,
        source_id: str,
        confidence: Optional[float] = None,
    ) -> bool:
        """
        根据告警类型自动选择队列发送消息

        Args:
            alarm_type: 告警类型（banner/absent/loitering/gathering）
            alarm_time: 告警时间
            event_id: 事件ID
            content: 告警内容
            source_id: 视频源ID
            confidence: 置信度（仅横幅识别需要）

        Returns:
            bool: 投递是否成功
        """
        if alarm_type == "banner":
            return await self.send_banner_alarm(
                alarm_time, event_id, content, source_id, confidence
            )
        elif alarm_type == "absent":
            return await self.send_absent_alarm(
                alarm_time, event_id, content, source_id
            )
        elif alarm_type == "loitering":
            return await self.send_loitering_alarm(
                alarm_time, event_id, content, source_id
            )
        elif alarm_type == "gathering":
            return await self.send_gathering_alarm(
                alarm_time, event_id, content, source_id
            )
        else:
            logger.error(f"未知的告警类型: {alarm_type}")
            return False

    @property
    def is_connected(self) -> bool:
        """
        检查连接状态

        Returns:
            bool: 是否已连接
        """
        return self._is_connected


# 全局生产者实例
_producer: Optional[MQProducer] = None


async def get_producer() -> MQProducer:
    """
    获取全局生产者实例（单例模式）

    Returns:
        MQProducer: 消息生产者实例
    """
    global _producer

    if _producer is None:
        _producer = MQProducer()
        await _producer.connect()

    return _producer


async def close_producer() -> None:
    """
    关闭全局生产者实例
    """
    global _producer

    if _producer:
        await _producer.close()
        _producer = None

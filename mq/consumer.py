"""
RabbitMQ消息消费者模块
监听4个分模块队列，消费消息后写入MySQL
支持ACK确认、幂等性保障、失败重入队
"""
import asyncio
import json
from datetime import datetime
from typing import Any, Callable, Dict, Optional

import aio_pika
from aio_pika.abc import AbstractIncomingMessage, AbstractChannel, AbstractConnection
from aio_pika.exceptions import AMQPError
from loguru import logger

from config.mq_config import (
    AlarmQueue,
    QUEUE_DURABLE,
    ALL_ALARM_QUEUES,
)
from db import SessionLocal
from db.models.alarm import Alarm
from mq.utils import deserialize_message, validate_message_format


# RabbitMQ连接配置
RABBITMQ_HOST = "localhost"
RABBITMQ_PORT = 5672
RABBITMQ_USER = "guest"
RABBITMQ_PASSWORD = "guest"
RABBITMQ_VHOST = "/"

# 消费配置
MAX_REQUEUE_COUNT = 5  # 最大重入队次数
PREFETCH_COUNT = 10  # 预取消息数量


def get_rabbitmq_url() -> str:
    """
    构建RabbitMQ连接URL

    Returns:
        str: RabbitMQ连接URL
    """
    from urllib.parse import quote
    return (
        f"amqp://{quote(RABBITMQ_USER)}:{quote(RABBITMQ_PASSWORD)}"
        f"@{RABBITMQ_HOST}:{RABBITMQ_PORT}/{quote(RABBITMQ_VHOST)}"
    )


class MQConsumer:
    """
    RabbitMQ消息消费者
    监听分模块队列，消费消息后写入MySQL
    支持ACK确认、幂等性保障、失败重入队
    """

    def __init__(self):
        """初始化消费者"""
        self._connection: Optional[AbstractConnection] = None
        self._channel: Optional[AbstractChannel] = None
        self._is_consuming = False
        self._requeue_counts: Dict[str, int] = {}  # 记录消息重入队次数

    async def connect(self) -> None:
        """
        建立RabbitMQ连接并声明队列
        """
        try:
            self._connection = await aio_pika.connect_robust(
                get_rabbitmq_url(),
                timeout=30,
            )
            self._channel = await self._connection.channel()

            # 设置预取数量
            await self._channel.set_qos(prefetch_count=PREFETCH_COUNT)

            # 声明所有分模块队列
            for queue_name in ALL_ALARM_QUEUES:
                await self._channel.declare_queue(
                    queue_name.value,
                    durable=QUEUE_DURABLE,
                )

            self._is_consuming = True
            logger.info(
                f"RabbitMQ消费者连接成功，已声明队列: {[q.value for q in ALL_ALARM_QUEUES]}"
            )

        except AMQPError as e:
            logger.error(f"RabbitMQ消费者连接失败: {e}")
            raise
        except Exception as e:
            logger.error(f"消费者连接异常: {e}")
            raise

    async def close(self) -> None:
        """
        关闭RabbitMQ连接
        """
        try:
            if self._connection and not self._connection.is_closed:
                await self._connection.close()
            self._is_consuming = False
            logger.info("RabbitMQ消费者连接已关闭")
        except Exception as e:
            logger.warning(f"关闭消费者连接时发生异常: {e}")

    async def _process_message(self, message: AbstractIncomingMessage) -> bool:
        """
        处理接收到的消息

        消息成功写入MySQL后返回True，否则返回False

        Args:
            message: RabbitMQ消息

        Returns:
            bool: 处理是否成功
        """
        message_id = message.message_id or "unknown"
        queue_name = message.routing_key or "unknown"

        logger.info(
            f"开始处理消息",
            extra={"message_id": message_id, "queue_name": queue_name}
        )

        try:
            # 反序列化消息
            message_data = deserialize_message(message.body)
            if not message_data:
                logger.error(
                    f"消息反序列化失败",
                    extra={"message_id": message_id, "queue_name": queue_name}
                )
                return False

            # 校验消息格式
            if not validate_message_format(message_data):
                logger.error(
                    f"消息格式校验失败",
                    extra={"message_id": message_id, "queue_name": queue_name}
                )
                return False

            # 幂等性检查：查询event_id是否已存在
            if await self._check_event_id_exists(message_data.get("event_id")):
                logger.info(
                    f"消息已存在（幂等性检查），跳过处理",
                    extra={
                        "message_id": message_id,
                        "queue_name": queue_name,
                        "event_id": message_data.get("event_id"),
                    }
                )
                return True  # 视为成功，不重复写入

            # 写入数据库
            success = await self._save_to_database(message_data, queue_name)

            if success:
                logger.info(
                    f"消息处理成功，已写入数据库",
                    extra={"message_id": message_id, "queue_name": queue_name}
                )
                return True
            else:
                logger.error(
                    f"消息写入数据库失败",
                    extra={"message_id": message_id, "queue_name": queue_name}
                )
                return False

        except Exception as e:
            logger.error(
                f"消息处理异常: {e}",
                extra={"message_id": message_id, "queue_name": queue_name}
            )
            return False

    async def _check_event_id_exists(self, event_id: str) -> bool:
        """
        检查event_id是否已存在（幂等性保障）

        Args:
            event_id: 事件ID

        Returns:
            bool: 是否已存在
        """
        try:
            session = SessionLocal()
            existing = session.query(Alarm).filter(Alarm.event_id == event_id).first()
            session.close()
            return existing is not None
        except Exception as e:
            logger.warning(f"查询event_id是否存在时发生异常: {e}")
            return False

    async def _save_to_database(
        self,
        message_data: Dict[str, Any],
        queue_name: str,
    ) -> bool:
        """
        将消息写入数据库

        Args:
            message_data: 消息数据
            queue_name: 队列名称

        Returns:
            bool: 是否写入成功
        """
        try:
            session = SessionLocal()

            # 解析告警时间
            alarm_time_str = message_data.get("alarm_time")
            if isinstance(alarm_time_str, str):
                alarm_time = datetime.fromisoformat(alarm_time_str.replace("Z", "+00:00"))
            else:
                alarm_time = datetime.now()

            # 创建告警记录
            alarm = Alarm(
                alarm_time=alarm_time,
                event_id=message_data.get("event_id"),
                alarm_type=message_data.get("alarm_type"),
                content=message_data.get("content"),
                source_id=message_data.get("source_id"),
                queue_name=queue_name,
                message_id=message_data.get("message_id"),
                confidence=message_data.get("confidence"),
                status="active",
            )

            session.add(alarm)
            session.commit()
            session.close()

            logger.debug(
                f"告警记录已写入数据库",
                extra={
                    "event_id": message_data.get("event_id"),
                    "queue_name": queue_name,
                }
            )
            return True

        except Exception as e:
            logger.error(f"数据库写入失败: {e}")
            try:
                session.rollback()
            except Exception:
                pass
            try:
                session.close()
            except Exception:
                pass
            return False

    async def _on_message(self, message: AbstractIncomingMessage) -> None:
        """
        消息回调处理函数

        Args:
            message: 接收到的消息
        """
        message_id = message.message_id or "unknown"
        queue_name = message.routing_key or "unknown"

        async with message.process(requeue=False):
            # 处理消息
            success = await self._process_message(message)

            if success:
                # 成功处理，手动ACK已在process中完成
                pass
            else:
                # 处理失败，尝试重入队
                await self._handle_failure(message, message_id, queue_name)

    async def _handle_failure(
        self,
        message: AbstractIncomingMessage,
        message_id: str,
        queue_name: str,
    ) -> None:
        """
        处理消费失败的消息

        超过最大重入队次数后记录ERROR并停止消费

        Args:
            message: 失败的消息
            message_id: 消息ID
            queue_name: 队列名称
        """
        # 获取重入队次数
        retry_count = self._requeue_counts.get(message_id, 0)

        if retry_count < MAX_REQUEUE_COUNT:
            # 重入队
            self._requeue_counts[message_id] = retry_count + 1

            # 重新发布消息
            try:
                await self._channel.default_exchange.publish(
                    message,
                    routing_key=queue_name,
                )
                logger.warning(
                    f"消息消费失败，重新入队 "
                    f"(重试 {retry_count + 1}/{MAX_REQUEUE_COUNT})",
                    extra={"message_id": message_id, "queue_name": queue_name}
                )
            except Exception as e:
                logger.error(
                    f"消息重新入队失败: {e}",
                    extra={"message_id": message_id, "queue_name": queue_name}
                )
        else:
            # 超过最大重试次数
            logger.error(
                f"消息消费失败，已达到最大重入队次数 {MAX_REQUEUE_COUNT}，停止消费",
                extra={"message_id": message_id, "queue_name": queue_name}
            )
            # 清除重试计数
            self._requeue_counts.pop(message_id, None)

    async def start_consuming(self) -> None:
        """
        开始消费消息
        监听所有分模块队列
        """
        if not self._is_consuming:
            await self.connect()

        logger.info("开始消费消息...")

        # 为每个队列创建消费者
        for queue_name in ALL_ALARM_QUEUES:
            queue = await self._channel.declare_queue(
                queue_name.value,
                durable=QUEUE_DURABLE,
            )

            await queue.consume(self._on_message)

            logger.info(
                f"已订阅队列: {queue_name.value}",
                extra={"queue_name": queue_name.value}
            )

        # 保持运行
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            logger.info("消费者任务被取消")
            await self.close()

    async def stop_consuming(self) -> None:
        """
        停止消费消息
        """
        self._is_consuming = False
        await self.close()
        logger.info("消费者已停止")


# 全局消费者实例
_consumer: Optional[MQConsumer] = None


async def get_consumer() -> MQConsumer:
    """
    获取全局消费者实例（单例模式）

    Returns:
        MQConsumer: 消息消费者实例
    """
    global _consumer

    if _consumer is None:
        _consumer = MQConsumer()
        await _consumer.connect()

    return _consumer


async def close_consumer() -> None:
    """
    关闭全局消费者实例
    """
    global _consumer

    if _consumer:
        await _consumer.close()
        _consumer = None

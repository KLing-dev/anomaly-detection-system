"""
队列状态查询接口
提供RabbitMQ队列状态、消息数查询功能
路径：/api/v1/mq/*
"""

import json
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Query
import aio_pika
from pydantic import BaseModel, Field

from api.response import success_response, error_response
from config.mq_config import AlarmQueue, ALL_ALARM_QUEUES, QUEUE_DESCRIPTION


# 创建路由
router = APIRouter(prefix="/api/v1/mq", tags=["队列管理"])


# RabbitMQ连接配置
RABBITMQ_HOST = "localhost"
RABBITMQ_PORT = 5672
RABBITMQ_USER = "guest"
RABBITMQ_PASSWORD = "guest"
RABBITMQ_VHOST = "/"


def get_rabbitmq_url() -> str:
    """构建RabbitMQ连接URL"""
    from urllib.parse import quote
    return (
        f"amqp://{quote(RABBITMQ_USER)}:{quote(RABBITMQ_PASSWORD)}"
        f"@{RABBITMQ_HOST}:{RABBITMQ_PORT}/{quote(RABBITMQ_VHOST)}"
    )


# 有效的队列名称列表
VALID_QUEUE_NAMES = ["warning_banner", "warning_absent", "warning_loitering", "warning_gathering"]


class QueueStatus(BaseModel):
    """队列状态响应模型"""

    queue_name: str
    queue_description: str
    message_count: int
    consumer_count: int
    durable: bool

    class Config:
        json_schema_extra = {
            "example": {
                "queue_name": "warning_banner",
                "queue_description": "横幅违规告警",
                "message_count": 10,
                "consumer_count": 2,
                "durable": True
            }
        }


async def get_queue_info(channel: aio_pika.abc.AbstractChannel, queue_name: str) -> Dict[str, Any]:
    """
    获取单个队列信息

    Args:
        channel: RabbitMQ通道
        queue_name: 队列名称

    Returns:
        队列信息字典
    """
    try:
        # 声明队列（不重复创建）
        queue = await channel.declare_queue(
            queue_name,
            durable=True,
            passive=True  # 只查询，不创建
        )

        # 获取队列信息
        info = await queue.get()

        return {
            "queue_name": queue_name,
            "message_count": info.message_count,
            "consumer_count": info.consumer_count,
            "durable": True
        }
    except Exception as e:
        return {
            "queue_name": queue_name,
            "message_count": 0,
            "consumer_count": 0,
            "durable": True,
            "error": str(e)
        }


@router.get("/queue/status", summary="查询队列状态", description="查询所有或指定队列的状态信息")
async def get_queue_status(
    queue_name: Optional[str] = Query(default=None, description="队列名称过滤")
):
    """
    查询队列状态接口

    参数:
        - queue_name: 队列名称（可选），不指定则返回所有队列状态

    返回:
        - 成功: 队列状态列表
        - 失败: 错误信息

    示例:
        GET /api/v1/mq/queue/status
        GET /api/v1/mq/queue/status?queue_name=warning_banner
    """
    # 校验queue_name参数
    if queue_name and queue_name not in VALID_QUEUE_NAMES:
        return error_response(
            code=400,
            msg=f"Invalid queue_name: {queue_name}. Must be one of {VALID_QUEUE_NAMES}"
        )

    # 确定要查询的队列列表
    queues_to_query = [queue_name] if queue_name else [q.value for q in ALL_ALARM_QUEUES]

    # 连接RabbitMQ
    try:
        connection = await aio_pika.connect_robust(
            get_rabbitmq_url(),
            timeout=10
        )
    except Exception as e:
        return error_response(
            code=500,
            msg=f"Failed to connect to RabbitMQ: {str(e)}"
        )

    try:
        channel = await connection.channel()

        # 查询每个队列的状态
        results: List[Dict[str, Any]] = []
        for q_name in queues_to_query:
            queue_info = await get_queue_info(channel, q_name)

            # 获取队列描述
            description = QUEUE_DESCRIPTION.get(
                AlarmQueue(q_name) if q_name in [e.value for e in AlarmQueue] else q_name,
                "未知队列"
            )

            results.append({
                "queue_name": queue_info["queue_name"],
                "queue_description": description,
                "message_count": queue_info["message_count"],
                "consumer_count": queue_info["consumer_count"],
                "durable": queue_info["durable"]
            })

        return success_response(
            data={
                "items": results,
                "total": len(results)
            },
            msg="success"
        )

    except Exception as e:
        return error_response(
            code=500,
            msg=f"Failed to get queue status: {str(e)}"
        )
    finally:
        await connection.close()


@router.get("/queue/list", summary="查询队列列表", description="列出所有已配置的告警队列")
def list_queues():
    """
    查询队列列表接口

    返回:
        - 成功: 队列配置信息列表

    示例:
        GET /api/v1/mq/queue/list
    """
    queues = []
    for alarm_queue in ALL_ALARM_QUEUES:
        queues.append({
            "queue_name": alarm_queue.value,
            "description": QUEUE_DESCRIPTION.get(alarm_queue, "未知队列"),
            "durable": True
        })

    return success_response(
        data={
            "items": queues,
            "total": len(queues)
        },
        msg="success"
    )


@router.get("/connection/status", summary="查询连接状态", description="查询RabbitMQ连接状态")
async def get_connection_status():
    """
    查询RabbitMQ连接状态接口

    返回:
        - 成功: 连接状态信息

    示例:
        GET /api/v1/mq/connection/status
    """
    try:
        # 尝试建立连接
        connection = await aio_pika.connect_robust(
            get_rabbitmq_url(),
            timeout=5
        )

        is_connected = not connection.is_closed
        await connection.close()

        return success_response(
            data={
                "connected": is_connected,
                "host": RABBITMQ_HOST,
                "port": RABBITMQ_PORT,
                "vhost": RABBITMQ_VHOST
            },
            msg="success" if is_connected else "connection failed"
        )

    except Exception as e:
        return error_response(
            code=500,
            msg=f"Failed to connect to RabbitMQ: {str(e)}"
        )


@router.get("/message/count", summary="查询消息数量", description="查询指定队列或所有队列的消息数量")
async def get_message_count(
    queue_name: Optional[str] = Query(default=None, description="队列名称")
):
    """
    查询消息数量接口

    参数:
        - queue_name: 队列名称（可选），不指定则返回所有队列消息数

    返回:
        - 成功: 消息数量信息

    示例:
        GET /api/v1/mq/message/count
        GET /api/v1/mq/message/count?queue_name=warning_banner
    """
    # 校验queue_name参数
    if queue_name and queue_name not in VALID_QUEUE_NAMES:
        return error_response(
            code=400,
            msg=f"Invalid queue_name: {queue_name}. Must be one of {VALID_QUEUE_NAMES}"
        )

    # 确定要查询的队列列表
    queues_to_query = [queue_name] if queue_name else [q.value for q in ALL_ALARM_QUEUES]

    # 连接RabbitMQ
    try:
        connection = await aio_pika.connect_robust(
            get_rabbitmq_url(),
            timeout=10
        )
    except Exception as e:
        return error_response(
            code=500,
            msg=f"Failed to connect to RabbitMQ: {str(e)}"
        )

    try:
        channel = await connection.channel()

        results: List[Dict[str, Any]] = []
        for q_name in queues_to_query:
            queue_info = await get_queue_info(channel, q_name)
            results.append({
                "queue_name": q_name,
                "message_count": queue_info["message_count"]
            })

        return success_response(
            data={
                "items": results,
                "total": sum(item["message_count"] for item in results)
            },
            msg="success"
        )

    except Exception as e:
        return error_response(
            code=500,
            msg=f"Failed to get message count: {str(e)}"
        )
    finally:
        await connection.close()

"""
消息队列工具模块
提供消息ID生成、JSON格式校验、重试装饰器等工具函数
"""
import json
import uuid
import functools
from typing import Any, Callable, Dict, Optional
from loguru import logger


def generate_message_id() -> str:
    """
    生成唯一消息ID

    Returns:
        str: UUID格式的消息ID
    """
    return str(uuid.uuid4())


def validate_message_format(message: Dict[str, Any]) -> bool:
    """
    校验消息格式是否符合规范

    必需字段：alarm_time、event_id、alarm_type、content、message_id

    Args:
        message: 待校验的消息字典

    Returns:
        bool: 格式是否有效
    """
    required_fields = ["alarm_time", "event_id", "alarm_type", "content", "message_id"]

    for field in required_fields:
        if field not in message:
            logger.warning(
                f"消息格式校验失败: 缺少必需字段 {field}",
                extra={"message_id": message.get("message_id", "unknown")}
            )
            return False

        if not message[field]:
            logger.warning(
                f"消息格式校验失败: 字段 {field} 为空",
                extra={"message_id": message.get("message_id", "unknown")}
            )
            return False

    # 校验alarm_type是否为有效类型
    valid_alarm_types = ["banner", "absent", "loitering", "gathering"]
    if message["alarm_type"] not in valid_alarm_types:
        logger.warning(
            f"消息格式校验失败: 无效的alarm_type类型 {message['alarm_type']}",
            extra={"message_id": message.get("message_id", "unknown")}
        )
        return False

    return True


def serialize_message(message: Dict[str, Any]) -> bytes:
    """
    序列化消息为JSON字节流

    Args:
        message: 待序列化的消息字典

    Returns:
        bytes: JSON格式的字节流
    """
    try:
        return json.dumps(message, ensure_ascii=False, indent=2).encode("utf-8")
    except (TypeError, ValueError) as e:
        logger.error(f"消息序列化失败: {e}")
        raise


def deserialize_message(message_body: bytes) -> Optional[Dict[str, Any]]:
    """
    反序列化消息字节流为字典

    Args:
        message_body: 消息字节流

    Returns:
        Optional[Dict[str, Any]]: 反序列化后的消息字典，失败返回None
    """
    try:
        return json.loads(message_body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.error(f"消息反序列化失败: {e}")
        return None


def retry_on_failure(
    max_retries: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: tuple = (Exception,)
) -> Callable:
    """
    消息发送失败重试装饰器

    使用指数退避策略，重试失败记录ERROR日志

    Args:
        max_retries: 最大重试次数
        delay: 初始延迟时间（秒）
        backoff: 退避倍数
        exceptions: 需要捕获的异常类型元组

    Returns:
        Callable: 装饰器函数
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            current_delay = delay
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e

                    if attempt < max_retries:
                        logger.warning(
                            f"消息投递失败，{current_delay:.1f}秒后重试 "
                            f"(尝试 {attempt + 1}/{max_retries + 1}): {e}",
                            extra={"function": func.__name__}
                        )
                        await asyncio.sleep(current_delay)
                        current_delay *= backoff
                    else:
                        logger.error(
                            f"消息投递失败，已达到最大重试次数 {max_retries + 1}: {e}",
                            extra={"function": func.__name__}
                        )

            raise last_exception

        return wrapper

    # 导入asyncio用于异步sleep
    import asyncio
    return decorator


def get_queue_name_by_alarm_type(alarm_type: str) -> str:
    """
    根据告警类型获取对应的队列名称

    Args:
        alarm_type: 告警类型（banner/absent/loitering/gathering）

    Returns:
        str: 对应的队列名称
    """
    queue_mapping = {
        "banner": "warning_banner",
        "absent": "warning_absent",
        "loitering": "warning_loitering",
        "gathering": "warning_gathering",
    }

    queue_name = queue_mapping.get(alarm_type)
    if not queue_name:
        logger.warning(f"未知的告警类型: {alarm_type}，使用默认队列")
        queue_name = "warning_banner"

    return queue_name


def build_alarm_message(
    alarm_time: str,
    event_id: str,
    alarm_type: str,
    content: str,
    source_id: str,
    confidence: Optional[float] = None,
) -> Dict[str, Any]:
    """
    构建标准化告警消息

    Args:
        alarm_time: 告警时间（ISO格式字符串）
        event_id: 事件ID（唯一标识）
        alarm_type: 告警类型
        content: 告警内容描述
        source_id: 视频源ID
        confidence: 置信度（横幅识别用）

    Returns:
        Dict[str, Any]: 标准化告警消息字典
    """
    message = {
        "alarm_time": alarm_time,
        "event_id": event_id,
        "alarm_type": alarm_type,
        "content": content,
        "message_id": generate_message_id(),
        "source_id": source_id,
    }

    # 横幅识别消息包含置信度字段
    if confidence is not None:
        message["confidence"] = confidence

    return message

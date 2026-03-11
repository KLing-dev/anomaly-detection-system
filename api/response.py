"""
统一响应格式定义
所有API接口遵循统一的响应结构：code、msg、data、request_id
"""

import uuid
from typing import Any, Optional
from pydantic import BaseModel, Field


class SuccessResponse(BaseModel):
    """
    成功响应模型
    响应格式：code=200, msg=成功, data=业务数据, request_id=请求追踪ID
    """

    code: int = Field(default=200, description="响应状态码，200表示成功")
    msg: str = Field(default="success", description="响应消息")
    data: Any = Field(default=None, description="业务数据，无数据时为空对象")
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="请求追踪ID")

    class Config:
        json_schema_extra = {
            "example": {
                "code": 200,
                "msg": "success",
                "data": {"id": 1, "name": "test"},
                "request_id": "550e8400-e29b-41d4-a716-446655440000"
            }
        }


class ErrorResponse(BaseModel):
    """
    错误响应模型
    响应格式：code=4xx/5xx, msg=错误信息, data=None, request_id=请求追踪ID
    """

    code: int = Field(description="响应状态码，4xx表示客户端错误，5xx表示服务端错误")
    msg: str = Field(description="错误描述信息")
    data: Optional[Any] = Field(default=None, description="错误时通常为空对象")
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="请求追踪ID")

    class Config:
        json_schema_extra = {
            "example": {
                "code": 400,
                "msg": "Invalid parameter: source_id is required",
                "data": None,
                "request_id": "550e8400-e29b-41d4-a716-446655440000"
            }
        }


def success_response(data: Any = None, msg: str = "success") -> dict:
    """
    创建成功响应字典

    Args:
        data: 业务数据，默认为None（空对象）
        msg: 成功消息，默认为"success"

    Returns:
        包含code、msg、data、request_id的字典
    """
    return {
        "code": 200,
        "msg": msg,
        "data": data if data is not None else {},
        "request_id": str(uuid.uuid4())
    }


def error_response(code: int, msg: str, data: Any = None) -> dict:
    """
    创建错误响应字典

    Args:
        code: 错误状态码（4xx/5xx）
        msg: 错误消息
        data: 额外数据，默认为None

    Returns:
        包含code、msg、data、request_id的字典
    """
    return {
        "code": code,
        "msg": msg,
        "data": data,
        "request_id": str(uuid.uuid4())
    }

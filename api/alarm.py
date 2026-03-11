"""
告警查询接口
提供告警记录的多维度查询、数据导出功能
路径：/api/v1/alarm/*
"""

import io
import csv
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from db import get_db
from db.models.alarm import Alarm
from api.response import success_response, error_response
from config.mq_config import AlarmQueue


# 创建路由
router = APIRouter(prefix="/api/v1/alarm", tags=["告警管理"])


# ==================== Pydantic请求/响应模型 ====================

class AlarmQuery(BaseModel):
    """告警查询请求模型"""

    queue_name: Optional[str] = Field(default=None, description="队列名称过滤")
    alarm_type: Optional[str] = Field(default=None, description="告警类型过滤")
    source_id: Optional[str] = Field(default=None, description="视频源ID过滤")
    status: Optional[str] = Field(default=None, description="告警状态过滤")
    start_time: Optional[datetime] = Field(default=None, description="开始时间")
    end_time: Optional[datetime] = Field(default=None, description="结束时间")


class AlarmResponse(BaseModel):
    """告警响应模型"""

    id: int
    alarm_time: datetime
    event_id: str
    alarm_type: str
    content: str
    source_id: str
    queue_name: str
    message_id: Optional[str]
    confidence: Optional[float]
    status: str
    create_time: datetime

    class Config:
        from_attributes = True


# 有效的队列名称列表
VALID_QUEUE_NAMES = ["warning_banner", "warning_absent", "warning_loitering", "warning_gathering"]

# 有效的告警类型
VALID_ALARM_TYPES = ["banner", "absent", "loitering", "gathering"]

# 有效的告警状态
VALID_STATUS = ["active", "resolved"]


# ==================== 接口实现 ====================

@router.get("/list", summary="查询告警列表", description="多维度查询告警记录，支持分页")
def list_alarms(
    queue_name: Optional[str] = Query(default=None, description="队列名称过滤"),
    alarm_type: Optional[str] = Query(default=None, description="告警类型过滤"),
    source_id: Optional[str] = Query(default=None, description="视频源ID过滤"),
    status: Optional[str] = Query(default=None, description="告警状态过滤"),
    start_time: Optional[datetime] = Query(default=None, description="开始时间"),
    end_time: Optional[datetime] = Query(default=None, description="结束时间"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量"),
    db: Session = Depends(get_db)
):
    """
    查询告警列表接口

    参数:
        - queue_name: 队列名称过滤（可选），可选值：warning_banner/warning_absent/warning_loitering/warning_gathering
        - alarm_type: 告警类型过滤（可选），可选值：banner/absent/loitering/gathering
        - source_id: 视频源ID过滤（可选）
        - status: 告警状态过滤（可选），可选值：active/resolved
        - start_time: 开始时间（可选）
        - end_time: 结束时间（可选）
        - page: 页码（可选，默认1）
        - page_size: 每页数量（可选，默认10）

    返回:
        - 成功: 告警列表及分页信息
        - 失败: 错误信息

    示例:
        GET /api/v1/alarm/list?queue_name=warning_banner&page=1&page_size=10
    """
    # 校验queue_name参数
    if queue_name and queue_name not in VALID_QUEUE_NAMES:
        return error_response(
            code=400,
            msg=f"Invalid queue_name: {queue_name}. Must be one of {VALID_QUEUE_NAMES}"
        )

    # 校验alarm_type参数
    if alarm_type and alarm_type not in VALID_ALARM_TYPES:
        return error_response(
            code=400,
            msg=f"Invalid alarm_type: {alarm_type}. Must be one of {VALID_ALARM_TYPES}"
        )

    # 校验status参数
    if status and status not in VALID_STATUS:
        return error_response(
            code=400,
            msg=f"Invalid status: {status}. Must be one of {VALID_STATUS}"
        )

    # 构建查询
    query = db.query(Alarm)

    # 应用筛选条件
    if queue_name:
        query = query.filter(Alarm.queue_name == queue_name)
    if alarm_type:
        query = query.filter(Alarm.alarm_type == alarm_type)
    if source_id:
        query = query.filter(Alarm.source_id == source_id)
    if status:
        query = query.filter(Alarm.status == status)
    if start_time:
        query = query.filter(Alarm.alarm_time >= start_time)
    if end_time:
        query = query.filter(Alarm.alarm_time <= end_time)

    # 统计总数
    total = query.count()

    # 分页
    offset = (page - 1) * page_size
    alarms = query.order_by(Alarm.alarm_time.desc())\
        .offset(offset)\
        .limit(page_size)\
        .all()

    # 构建响应数据
    items = [
        {
            "id": alarm.id,
            "alarm_time": alarm.alarm_time.isoformat(),
            "event_id": alarm.event_id,
            "alarm_type": alarm.alarm_type,
            "content": alarm.content,
            "source_id": alarm.source_id,
            "queue_name": alarm.queue_name,
            "message_id": alarm.message_id,
            "confidence": alarm.confidence,
            "status": alarm.status,
            "create_time": alarm.create_time.isoformat()
        }
        for alarm in alarms
    ]

    return success_response(
        data={
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size
        },
        msg="success"
    )


@router.get("/get", summary="查询告警详情", description="根据告警ID查询告警详情")
def get_alarm(
    alarm_id: int = Query(..., description="告警ID"),
    db: Session = Depends(get_db)
):
    """
    查询单个告警接口

    参数:
        - alarm_id: 告警ID（必填）

    返回:
        - 成功: 告警详情
        - 失败: 错误信息
    """
    alarm = db.query(Alarm).filter(Alarm.id == alarm_id).first()

    if not alarm:
        return error_response(
            code=404,
            msg=f"Alarm with id {alarm_id} not found"
        )

    return success_response(
        data={
            "id": alarm.id,
            "alarm_time": alarm.alarm_time.isoformat(),
            "event_id": alarm.event_id,
            "alarm_type": alarm.alarm_type,
            "content": alarm.content,
            "source_id": alarm.source_id,
            "queue_name": alarm.queue_name,
            "message_id": alarm.message_id,
            "confidence": alarm.confidence,
            "status": alarm.status,
            "create_time": alarm.create_time.isoformat()
        },
        msg="success"
    )


@router.get("/statistics", summary="告警统计", description="按类型或队列统计告警数量")
def alarm_statistics(
    group_by: str = Query("queue_name", description="分组字段：queue_name/alarm_type/status"),
    db: Session = Depends(get_db)
):
    """
    告警统计接口

    参数:
        - group_by: 分组字段（必填），可选值：queue_name/alarm_type/status

    返回:
        - 成功: 统计数据
        - 失败: 错误信息
    """
    valid_group_by = ["queue_name", "alarm_type", "status"]
    if group_by not in valid_group_by:
        return error_response(
            code=400,
            msg=f"Invalid group_by: {group_by}. Must be one of {valid_group_by}"
        )

    # 按指定字段分组统计
    if group_by == "queue_name":
        results = db.query(
            Alarm.queue_name,
            db.func.count(Alarm.id).label("count")
        ).group_by(Alarm.queue_name).all()

        data = [{"name": r.queue_name, "count": r.count} for r in results]
    elif group_by == "alarm_type":
        results = db.query(
            Alarm.alarm_type,
            db.func.count(Alarm.id).label("count")
        ).group_by(Alarm.alarm_type).all()

        data = [{"name": r.alarm_type, "count": r.count} for r in results]
    else:  # status
        results = db.query(
            Alarm.status,
            db.func.count(Alarm.id).label("count")
        ).group_by(Alarm.status).all()

        data = [{"name": r.status, "count": r.count} for r in results]

    # 统计总数
    total = sum(item["count"] for item in data)

    return success_response(
        data={
            "group_by": group_by,
            "items": data,
            "total": total
        },
        msg="success"
    )


@router.post("/update_status", summary="更新告警状态", description="更新告警处理状态")
def update_alarm_status(
    alarm_id: int = Query(..., description="告警ID"),
    status: str = Query(..., description="新状态"),
    db: Session = Depends(get_db)
):
    """
    更新告警状态接口

    参数:
        - alarm_id: 告警ID（必填）
        - status: 新状态（必填），可选值：active/resolved

    返回:
        - 成功: 更新成功消息
        - 失败: 错误信息
    """
    # 校验status参数
    if status not in VALID_STATUS:
        return error_response(
            code=400,
            msg=f"Invalid status: {status}. Must be one of {VALID_STATUS}"
        )

    # 查询告警
    alarm = db.query(Alarm).filter(Alarm.id == alarm_id).first()

    if not alarm:
        return error_response(
            code=404,
            msg=f"Alarm with id {alarm_id} not found"
        )

    # 更新状态
    alarm.status = status

    try:
        db.commit()
        return success_response(
            data={
                "alarm_id": alarm_id,
                "status": status
            },
            msg="Alarm status updated successfully"
        )
    except Exception as e:
        db.rollback()
        return error_response(code=500, msg=f"Failed to update alarm status: {str(e)}")


@router.get("/export", summary="导出告警数据", description="导出告警记录为CSV格式")
def export_alarms(
    queue_name: Optional[str] = Query(default=None, description="队列名称过滤"),
    alarm_type: Optional[str] = Query(default=None, description="告警类型过滤"),
    source_id: Optional[str] = Query(default=None, description="视频源ID过滤"),
    status: Optional[str] = Query(default=None, description="告警状态过滤"),
    start_time: Optional[datetime] = Query(default=None, description="开始时间"),
    end_time: Optional[datetime] = Query(default=None, description="结束时间"),
    db: Session = Depends(get_db)
):
    """
    导出告警数据接口

    参数:
        - queue_name: 队列名称过滤（可选）
        - alarm_type: 告警类型过滤（可选）
        - source_id: 视频源ID过滤（可选）
        - status: 告警状态过滤（可选）
        - start_time: 开始时间（可选）
        - end_time: 结束时间（可选）

    返回:
        - 成功: CSV文件下载
        - 失败: 错误信息
    """
    # 校验参数
    if queue_name and queue_name not in VALID_QUEUE_NAMES:
        return error_response(
            code=400,
            msg=f"Invalid queue_name: {queue_name}. Must be one of {VALID_QUEUE_NAMES}"
        )

    if alarm_type and alarm_type not in VALID_ALARM_TYPES:
        return error_response(
            code=400,
            msg=f"Invalid alarm_type: {alarm_type}. Must be one of {VALID_ALARM_TYPES}"
        )

    if status and status not in VALID_STATUS:
        return error_response(
            code=400,
            msg=f"Invalid status: {status}. Must be one of {VALID_STATUS}"
        )

    # 构建查询
    query = db.query(Alarm)

    # 应用筛选条件
    if queue_name:
        query = query.filter(Alarm.queue_name == queue_name)
    if alarm_type:
        query = query.filter(Alarm.alarm_type == alarm_type)
    if source_id:
        query = query.filter(Alarm.source_id == source_id)
    if status:
        query = query.filter(Alarm.status == status)
    if start_time:
        query = query.filter(Alarm.alarm_time >= start_time)
    if end_time:
        query = query.filter(Alarm.alarm_time <= end_time)

    # 获取所有符合条件的记录
    alarms = query.order_by(Alarm.alarm_time.desc()).all()

    # 生成CSV
    output = io.StringIO()
    writer = csv.writer(output)

    # 写入表头
    writer.writerow([
        "ID", "告警时间", "事件ID", "告警类型", "内容",
        "视频源ID", "队列名称", "消息ID", "置信度", "状态", "创建时间"
    ])

    # 写入数据
    for alarm in alarms:
        writer.writerow([
            alarm.id,
            alarm.alarm_time.strftime("%Y-%m-%d %H:%M:%S"),
            alarm.event_id,
            alarm.alarm_type,
            alarm.content,
            alarm.source_id,
            alarm.queue_name,
            alarm.message_id or "",
            alarm.confidence if alarm.confidence else "",
            alarm.status,
            alarm.create_time.strftime("%Y-%m-%d %H:%M:%S")
        ])

    # 返回CSV文件
    csv_content = output.getvalue()
    output.close()

    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=alarms_{datetime.now().strftime('%Y%m%d%H%M%S')}.csv"
        }
    )

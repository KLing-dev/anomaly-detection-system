"""
视频源管理接口
提供视频源的增删改查、启用禁用、帧预览功能
路径：/api/v1/video_source/*
"""

import uuid
import base64
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from db import get_db
from db.models.video_source import VideoSource
from api.response import success_response, error_response
from config.video_config import DEFAULT_FPS, TARGET_RESOLUTION
from video.stream_parser import StreamParser
from video.frame_processor import FrameProcessor


# 创建路由
router = APIRouter(prefix="/api/v1/video_source", tags=["视频源管理"])


# ==================== Pydantic请求/响应模型 ====================

class VideoSourceCreate(BaseModel):
    """视频源创建请求模型"""

    source_id: str = Field(..., description="视频源唯一标识ID")
    source_name: str = Field(..., description="视频源名称")
    source_type: str = Field(..., description="视频类型：local/rtsp/http_flv")
    source_url: str = Field(..., description="视频流地址或本地文件路径")
    region_config: Optional[dict] = Field(default=None, description="区域配置JSON")
    is_enabled: bool = Field(default=True, description="是否启用")

    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "cam_001",
                "source_name": "东门摄像头",
                "source_type": "rtsp",
                "source_url": "rtsp://192.168.1.100:554/stream",
                "region_config": {"area": [[100, 100], [500, 500]]},
                "is_enabled": True
            }
        }


class VideoSourceUpdate(BaseModel):
    """视频源更新请求模型"""

    source_name: Optional[str] = Field(default=None, description="视频源名称")
    source_url: Optional[str] = Field(default=None, description="视频流地址")
    region_config: Optional[dict] = Field(default=None, description="区域配置JSON")
    is_enabled: Optional[bool] = Field(default=None, description="是否启用")


class VideoSourceResponse(BaseModel):
    """视频源响应模型"""

    id: int
    source_id: str
    source_name: str
   
    source_url: str
    region_config: Optional[dict]
    source_type: str
    is_enabled: bool
    create_time: datetime

    class Config:
        from_attributes = True


class FramePreviewResponse(BaseModel):
    """帧预览响应模型"""

    source_id: str
    frame_base64: str
    frame_time: datetime
    width: int
    height: int

    class Config:
        from_attributes = True


# ==================== 接口实现 ====================

@router.post("/add", summary="添加视频源", description="创建新的视频源配置")
def add_video_source(
    video_data: VideoSourceCreate,
    db: Session = Depends(get_db)
):
    """
    添加视频源接口

    参数:
        - source_id: 视频源唯一标识ID（必填）
        - source_name: 视频源名称（必填）
        - source_type: 视频类型：local/rtsp/http_flv（必填）
        - source_url: 视频流地址或本地文件路径（必填）
        - region_config: 区域配置JSON（可选）
        - is_enabled: 是否启用（可选，默认True）

    返回:
        - 成功: 视频源信息
        - 失败: 错误信息
    """
    # 校验视频类型
    valid_types = ["local", "rtsp", "http_flv"]
    if video_data.source_type not in valid_types:
        return error_response(
            code=400,
            msg=f"Invalid source_type: {video_data.source_type}. Must be one of {valid_types}"
        )

    # 检查source_id是否已存在
    existing = db.query(VideoSource).filter(
        VideoSource.source_id == video_data.source_id
    ).first()
    if existing:
        return error_response(
            code=400,
            msg=f"Video source with source_id '{video_data.source_id}' already exists"
        )

    # 创建视频源
    video_source = VideoSource(
        source_id=video_data.source_id,
        source_name=video_data.source_name,
        source_type=video_data.source_type,
        source_url=video_data.source_url,
        region_config=video_data.region_config,
        is_enabled=video_data.is_enabled
    )

    try:
        db.add(video_source)
        db.commit()
        db.refresh(video_source)
        return success_response(
            data={
                "id": video_source.id,
                "source_id": video_source.source_id,
                "source_name": video_source.source_name,
                "source_type": video_source.source_type,
                "source_url": video_source.source_url,
                "region_config": video_source.region_config,
                "is_enabled": video_source.is_enabled,
                "create_time": video_source.create_time.isoformat()
            },
            msg="Video source added successfully"
        )
    except Exception as e:
        db.rollback()
        return error_response(code=500, msg=f"Failed to add video source: {str(e)}")


@router.delete("/delete", summary="删除视频源", description="根据source_id删除视频源")
def delete_video_source(
    source_id: str,
    db: Session = Depends(get_db)
):
    """
    删除视频源接口

    参数:
        - source_id: 视频源唯一标识ID（必填）

    返回:
        - 成功: 删除成功消息
        - 失败: 错误信息
    """
    video_source = db.query(VideoSource).filter(
        VideoSource.source_id == source_id
    ).first()

    if not video_source:
        return error_response(
            code=404,
            msg=f"Video source with source_id '{source_id}' not found"
        )

    try:
        db.delete(video_source)
        db.commit()
        return success_response(
            data={"source_id": source_id},
            msg="Video source deleted successfully"
        )
    except Exception as e:
        db.rollback()
        return error_response(code=500, msg=f"Failed to delete video source: {str(e)}")


@router.put("/update", summary="更新视频源", description="根据source_id更新视频源信息")
def update_video_source(
    source_id: str,
    video_data: VideoSourceUpdate,
    db: Session = Depends(get_db)
):
    """
    更新视频源接口

    参数:
        - source_id: 视频源唯一标识ID（必填）
        - source_name: 视频源名称（可选）
        - source_url: 视频流地址（可选）
        - region_config: 区域配置JSON（可选）
        - is_enabled: 是否启用（可选）

    返回:
        - 成功: 更新后的视频源信息
        - 失败: 错误信息
    """
    video_source = db.query(VideoSource).filter(
        VideoSource.source_id == source_id
    ).first()

    if not video_source:
        return error_response(
            code=404,
            msg=f"Video source with source_id '{source_id}' not found"
        )

    # 更新字段
    update_data = video_data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(video_source, key, value)

    try:
        db.commit()
        db.refresh(video_source)
        return success_response(
            data={
                "id": video_source.id,
                "source_id": video_source.source_id,
                "source_name": video_source.source_name,
                "source_type": video_source.source_type,
                "source_url": video_source.source_url,
                "region_config": video_source.region_config,
                "is_enabled": video_source.is_enabled,
                "create_time": video_source.create_time.isoformat()
            },
            msg="Video source updated successfully"
        )
    except Exception as e:
        db.rollback()
        return error_response(code=500, msg=f"Failed to update video source: {str(e)}")


@router.get("/get", summary="查询视频源", description="根据source_id查询视频源详情")
def get_video_source(
    source_id: str,
    db: Session = Depends(get_db)
):
    """
    查询单个视频源接口

    参数:
        - source_id: 视频源唯一标识ID（必填）

    返回:
        - 成功: 视频源详情
        - 失败: 错误信息
    """
    video_source = db.query(VideoSource).filter(
        VideoSource.source_id == source_id
    ).first()

    if not video_source:
        return error_response(
            code=404,
            msg=f"Video source with source_id '{source_id}' not found"
        )

    return success_response(
        data={
            "id": video_source.id,
            "source_id": video_source.source_id,
            "source_name": video_source.source_name,
            "source_type": video_source.source_type,
            "source_url": video_source.source_url,
            "region_config": video_source.region_config,
            "is_enabled": video_source.is_enabled,
            "create_time": video_source.create_time.isoformat()
        },
        msg="success"
    )


@router.get("/list", summary="查询视频源列表", description="查询所有视频源或按条件筛选")
def list_video_sources(
    source_type: Optional[str] = None,
    is_enabled: Optional[bool] = None,
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量"),
    db: Session = Depends(get_db)
):
    """
    查询视频源列表接口

    参数:
        - source_type: 视频类型筛选（可选）
        - is_enabled: 是否启用筛选（可选）
        - page: 页码（可选，默认1）
        - page_size: 每页数量（可选，默认10）

    返回:
        - 成功: 视频源列表及分页信息
        - 失败: 错误信息
    """
    query = db.query(VideoSource)

    # 应用筛选条件
    if source_type:
        query = query.filter(VideoSource.source_type == source_type)
    if is_enabled is not None:
        query = query.filter(VideoSource.is_enabled == is_enabled)

    # 统计总数
    total = query.count()

    # 分页
    offset = (page - 1) * page_size
    video_sources = query.order_by(VideoSource.create_time.desc())\
        .offset(offset)\
        .limit(page_size)\
        .all()

    # 构建响应数据
    items = [
        {
            "id": vs.id,
            "source_id": vs.source_id,
            "source_name": vs.source_name,
            "source_type": vs.source_type,
            "source_url": vs.source_url,
            "region_config": vs.region_config,
            "is_enabled": vs.is_enabled,
            "create_time": vs.create_time.isoformat()
        }
        for vs in video_sources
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


@router.post("/enable", summary="启用视频源", description="启用指定视频源的检测")
def enable_video_source(
    source_id: str,
    db: Session = Depends(get_db)
):
    """
    启用视频源接口

    参数:
        - source_id: 视频源唯一标识ID（必填）

    返回:
        - 成功: 启用成功消息
        - 失败: 错误信息
    """
    video_source = db.query(VideoSource).filter(
        VideoSource.source_id == source_id
    ).first()

    if not video_source:
        return error_response(
            code=404,
            msg=f"Video source with source_id '{source_id}' not found"
        )

    if video_source.is_enabled:
        return success_response(
            data={"source_id": source_id},
            msg="Video source is already enabled"
        )

    video_source.is_enabled = True

    try:
        db.commit()
        return success_response(
            data={"source_id": source_id},
            msg="Video source enabled successfully"
        )
    except Exception as e:
        db.rollback()
        return error_response(code=500, msg=f"Failed to enable video source: {str(e)}")


@router.post("/disable", summary="禁用视频源", description="禁用指定视频源的检测")
def disable_video_source(
    source_id: str,
    db: Session = Depends(get_db)
):
    """
    禁用视频源接口

    参数:
        - source_id: 视频源唯一标识ID（必填）

    返回:
        - 成功: 禁用成功消息
        - 失败: 错误信息
    """
    video_source = db.query(VideoSource).filter(
        VideoSource.source_id == source_id
    ).first()

    if not video_source:
        return error_response(
            code=404,
            msg=f"Video source with source_id '{source_id}' not found"
        )

    if not video_source.is_enabled:
        return success_response(
            data={"source_id": source_id},
            msg="Video source is already disabled"
        )

    video_source.is_enabled = False

    try:
        db.commit()
        return success_response(
            data={"source_id": source_id},
            msg="Video source disabled successfully"
        )
    except Exception as e:
        db.rollback()
        return error_response(code=500, msg=f"Failed to disable video source: {str(e)}")


@router.get("/preview", summary="帧预览", description="获取视频源的实时帧或指定帧")
def preview_frame(
    source_id: str,
    db: Session = Depends(get_db)
):
    """
    帧预览接口

    参数:
        - source_id: 视频源唯一标识ID（必填）

    返回:
        - 成功: Base64编码的帧图像
        - 失败: 错误信息
    """
    # 查询视频源
    video_source = db.query(VideoSource).filter(
        VideoSource.source_id == source_id
    ).first()

    if not video_source:
        return error_response(
            code=404,
            msg=f"Video source with source_id '{source_id}' not found"
        )

    # 初始化流解析器
    parser = StreamParser(
        source_url=video_source.source_url,
        source_type=video_source.source_type,
        fps=DEFAULT_FPS
    )

    # 连接视频流
    if not parser.connect():
        return error_response(
            code=400,
            msg=f"Failed to connect to video source: {video_source.source_url}"
        )

    # 提取单帧
    frame = parser.read_frame()
    parser.release()

    if frame is None:
        return error_response(
            code=400,
            msg="Failed to extract frame from video source"
        )

    # 帧预处理
    processor = FrameProcessor(target_resolution=TARGET_RESOLUTION)
    processed_frame = processor.preprocess(frame)

    # 转换为Base64
    import cv2
    import numpy as np

    # 编码为JPEG
    success, encoded_frame = cv2.imencode('.jpg', processed_frame)
    if not success:
        return error_response(
            code=500,
            msg="Failed to encode frame to JPEG"
        )

    # Base64编码
    frame_base64 = base64.b64encode(encoded_frame.tobytes()).decode('utf-8')

    height, width = processed_frame.shape[:2]

    return success_response(
        data={
            "source_id": source_id,
            "frame_base64": frame_base64,
            "frame_time": datetime.now().isoformat(),
            "width": width,
            "height": height
        },
        msg="Frame preview generated successfully"
    )

"""
FastAPI应用入口
整合所有路由，配置CORS和Swagger文档
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from api.video_source import router as video_source_router
from api.alarm import router as alarm_router
from api.mq import router as mq_router


# 创建FastAPI应用
app = FastAPI(
    title="异常行为识别系统API",
    description="""
    ## 功能模块

    - **视频源管理**：视频源的增删改查、启用禁用、帧预览
    - **告警管理**：告警记录的多维度查询、状态更新、数据导出
    - **队列管理**：RabbitMQ队列状态查询、消息数统计

    ## 队列说明

    - `warning_banner`：横幅违规告警队列
    - `warning_absent`：人员离岗告警队列
    - `warning_loitering`：人员徘徊告警队列
    - `warning_gathering`：人员聚集告警队列
    """,
    version="v1",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json"
)


# 配置CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 允许所有来源
    allow_credentials=True,
    allow_methods=["*"],  # 允许所有方法
    allow_headers=["*"],  # 允许所有请求头
)


# 注册路由
app.include_router(video_source_router)
app.include_router(alarm_router)
app.include_router(mq_router)


@app.get("/", summary="根路径", tags=["系统"])
def root():
    """
    根路径

    返回:
        API基本信息
    """
    return {
        "message": "异常行为识别系统API",
        "version": "v1",
        "docs": "/docs"
    }


@app.get("/health", summary="健康检查", tags=["系统"])
def health_check():
    """
    健康检查接口

    返回:
        系统状态
    """
    return {
        "status": "healthy",
        "service": "abnormal_detection"
    }


# 启动事件
@app.on_event("startup")
async def startup_event():
    """应用启动时的初始化操作"""
    logger.info("FastAPI应用启动中...")


# 关闭事件
@app.on_event("shutdown")
async def shutdown_event():
    """应用关闭时的清理操作"""
    logger.info("FastAPI应用关闭中...")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )

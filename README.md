# anomaly-detection-system
基于计算机视觉与前后端分离架构的轻量化异常行为识别系统，支持横幅违规识别、人员离岗识别、人员徘徊识别、人员聚集识别四大核心能力，适配本地视频文件与网络视频流（RTSP/HTTP-FLV）双输入模式，依托FastAPI提供标准化API，通过RabbitMQ分模块队列实现告警消息可靠投递，MySQL存储核心业务数据。

## 一、项目概述
### 1.1 核心目标
构建轻量化、工程规范严格的异常行为识别系统，实现：
- 视频源（本地文件/网络流）统一管理与实时帧提取；
- 四大异常行为精准识别，识别结果关联视频源溯源；
- 分模块RabbitMQ队列告警投递，保障消息不丢失、低延迟；
- 标准化API、数据存储与工程规范，适配快速部署与维护。

### 1.2 核心功能
| 功能模块         | 核心能力                                                                 |
|------------------|--------------------------------------------------------------------------|
| 视频源管理       | 本地视频/网络流（RTSP/HTTP-FLV）配置、启用/禁用、预览（Base64帧）|
| 横幅违规识别     | YOLOv12检测横幅 + PaddleOCR文字提取 + 违规词匹配 + 专属队列告警          |
| 人员离岗识别     | 面部匹配 + 离岗时长统计 + 首次/持续/解除告警 + 专属队列投递              |
| 人员徘徊识别     | 区域配置 + ByteTrack人员跟踪 + 停留时长统计 + 专属队列告警              |
| 人员聚集识别     | 区域计数 + 三级等级判定（轻/中/紧） + 等级变更/解除告警 + 专属队列投递   |
| RabbitMQ告警     | 4个分模块队列（持久化）+ 异步投递 + ACK确认 + 消费端幂等性保障          |
| 告警管理         | 告警记录存储（关联队列名称）、多维度查询、数据导出                       |

## 二、技术栈
### 2.1 架构层与技术选型（含版本要求）
| 架构层       | 技术选型                          | 版本/配置要求                                                         |
|--------------|-----------------------------------|-----------------------------------------------------------------------|
| 后端框架     | FastAPI                           | 0.104.1（保留Swagger文档 `/docs`）|
| 编程语言     | Python                            | 3.11.5（固定版本，避免依赖兼容问题）|
| 计算机视觉   | YOLOv12/ByteTrack/PaddleOCR       | YOLOv12轻量化版、ByteTrack最新稳定版、PaddleOCR 2.7.0（轻量版）|
| 视频处理     | OpenCV/ffmpeg-python              | OpenCV 4.8.1.78、ffmpeg-python 0.2.0+                                 |
| 消息队列     | RabbitMQ/aio-pika                 | RabbitMQ 3.12、aio-pika 9.0+（异步投递）|
| 数据存储     | MySQL/SQLAlchemy                  | MySQL 8.0、SQLAlchemy 2.0.23（ORM）|
| 环境管理     | conda                             | ≥23.0（提供`environment.yml`）|
| 日志管理     | loguru                            | 0.7.2+（分级日志、链路溯源）|
| 测试工具     | pytest/httpx                      | pytest 7.4+、httpx 0.25+                                              |
| 其他工具     | tenacity/python-dotenv            | tenacity 8.2.3+（重试）、python-dotenv 1.0.0（环境变量）|

### 2.2 核心依赖清单
核心依赖已整合至项目根目录`environment.yml`，关键依赖如下：
```yaml
name: abnormal_detection
channels:
  - defaults
  - conda-forge
dependencies:
  - python=3.11.5
  - fastapi=0.104.1
  - uvicorn=0.24.0
  - pika=1.3.2
  - aio-pika=9.0.0
  - opencv-python=4.8.1.78
  - ffmpeg-python=0.2.0
  - paddleocr=2.7.0
  - mysql-connector-python=8.2.0
  - sqlalchemy=2.0.23
  - loguru=0.7.2
  - tenacity=8.2.3
  - python-dotenv=1.0.0
  - pytest=7.4.3
  - httpx=0.25.2
  - numpy=1.26.2
  - pillow=10.1.0
```

## 三、项目结构
```
anomaly-detection-system/
├── config/                  # 配置模块
│   ├── __init__.py
│   ├── log_config.py        # 日志配置（loguru）
│   ├── mq_config.py         # RabbitMQ分模块队列配置
│   ├── model_config.py      # 模型路径/参数配置
│   └── video_config.py      # 视频流/帧配置
├── db/                      # 数据库模块
│   ├── __init__.py
│   ├── models/              # SQLAlchemy ORM模型
│   │   ├── __init__.py
│   │   ├── alarm.py         # 告警表模型（含queue_name）
│   │   ├── keyword.py       # 违规词库模型
│   │   └── video_source.py  # 视频源表模型
│   ├── init_db.py           # 数据库初始化脚本
│   └── backup_db.py         # 数据备份脚本
├── mq/                      # RabbitMQ分模块队列
│   ├── __init__.py
│   ├── producer.py          # 分模块消息生产者（异步）
│   ├── consumer.py          # 分模块消息消费者（ACK确认）
│   └── utils.py             # 消息格式校验/重试工具
├── video/                   # 视频处理模块
│   ├── __init__.py
│   ├── source_manager.py    # 视频源增删改查/启用禁用
│   ├── stream_parser.py     # 视频流/本地文件解析（帧提取）
│   ├── frame_processor.py   # 帧预处理（缩放/灰度校正）
│   └── tracker.py           # ByteTrack人员跟踪
├── recognition/             # 核心识别模块
│   ├── __init__.py
│   ├── banner.py            # 横幅违规识别
│   ├── absent.py            # 人员离岗识别
│   ├── loitering.py         # 人员徘徊识别
│   ├── gathering.py         # 人员聚集识别
│   └── model_loader.py      # YOLOv12/PaddleOCR单例加载
├── api/                     # FastAPI接口
│   ├── __init__.py
│   ├── main.py              # 接口入口（启动文件）
│   ├── video_source.py      # 视频源管理接口
│   ├── alarm.py             # 告警查询/导出接口
│   ├── mq.py                # 队列状态查询接口
│   └── response.py          # 统一响应格式
├── test/                    # 测试模块
│   ├── __init__.py
│   ├── test_db.py           # 数据库测试
│   ├── test_mq.py           # 队列投递/消费测试
│   ├── test_video.py        # 视频流解析测试
│   ├── test_recognition.py  # 识别模块测试
│   └── test_api.py          # 接口测试
├── logs/                    # 日志目录（自动生成）
├── models/                  # 模型文件目录（YOLOv12/PaddleOCR）
├── video_files/             # 本地视频文件存储目录
├── environment.yml          # conda环境配置
├── run.py                   # 一键启动脚本
├── .env                     # 环境变量（数据库/MQ连接信息）
└── README.md                # 项目说明文档
```

## 四、快速开始
### 4.1 环境准备
1. 克隆项目仓库：
   ```bash
   git clone https://github.com/your-username/anomaly-detection-system.git
   cd anomaly-detection-system
   ```
2. 创建并激活conda环境：
   ```bash
   # 创建环境
   conda env create -f environment.yml
   # 激活环境
   conda activate abnormal_detection
   ```

### 4.2 配置项设置
1. 复制`.env.example`为`.env`（若未提供则新建），填写核心配置：
   ```env
   # MySQL配置
   MYSQL_HOST=127.0.0.1
   MYSQL_PORT=3306
   MYSQL_USER=root
   MYSQL_PASSWORD=your_password
   MYSQL_DB=anomaly_detection

   # RabbitMQ配置
   RABBITMQ_HOST=127.0.0.1
   RABBITMQ_PORT=5672
   RABBITMQ_USER=guest
   RABBITMQ_PASSWORD=guest

   # 视频配置
   FRAME_RATE=10
   FRAME_RESOLUTION=1920x1080

   # 识别配置
   DETECTION_CONFIDENCE=0.7
   ABSENT_THRESHOLD_MINUTES=10
   LOITERING_THRESHOLD_MINUTES=10
   GATHERING_LIGHT=5
   GATHERING_MEDIUM=10
   GATHERING_URGENT=20
   ```

### 4.3 数据库初始化
```bash
python db/init_db.py
```
执行后自动创建数据库、表结构（含`t_alarm`表`queue_name`字段），并插入测试数据。

### 4.4 RabbitMQ准备
1. 启动RabbitMQ服务（本地/服务器）：
   ```bash
   # 本地Docker启动示例
   docker run -d --name rabbitmq -p 5672:5672 -p 15672:15672 rabbitmq:3.12-management
   ```
2. 验证分模块队列创建：执行`mq/producer.py`初始化脚本，自动创建4个专属队列：
   - `warning_banner`（横幅违规）
   - `warning_absent`（人员离岗）
   - `warning_loitering`（人员徘徊）
   - `warning_gathering`（人员聚集）

### 4.5 启动服务
#### 方式1：一键启动（推荐）
```bash
python run.py
```
自动启动：FastAPI接口服务 + 视频流识别服务 + RabbitMQ消费服务。

#### 方式2：单独启动
1. 启动FastAPI接口：
   ```bash
   uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
   ```
2. 启动RabbitMQ消费端：
   ```bash
   python mq/consumer.py --queue all  # 监听所有分模块队列
   ```
3. 启动视频流识别：
   ```bash
   python video/stream_parser.py --source_id VS001  # 指定视频源ID
   ```

### 4.6 访问接口文档
启动FastAPI后，访问`http://127.0.0.1:8000/docs`即可查看Swagger接口文档，支持接口在线调试。

## 五、核心功能说明
### 5.1 视频源管理
- 支持本地视频文件（MP4/AVI）与网络流（RTSP/HTTP-FLV）配置；
- 视频源启用/禁用，同一时间仅支持单视频源实时识别（轻量化设计）；
- 预览接口返回视频帧Base64编码，适配前端展示。

### 5.2 四大识别模块
#### 5.2.1 横幅违规识别
1. YOLOv12检测视频帧中横幅区域（坐标+置信度）；
2. PaddleOCR提取横幅文字内容；
3. 与违规词库模糊匹配，匹配成功则向`warning_banner`队列投递告警消息；
4. 消息包含横幅坐标、OCR文字、匹配关键词、视频源ID等信息。

#### 5.2.2 人员离岗识别
1. 录入人员面部信息、站岗时间段、允许离岗时长；
2. 实时面部匹配判定在岗状态，离岗时长超阈值触发首次告警（`warning_absent`）；
3. 离岗持续时每5分钟推送持续告警，人员回岗推送解除告警。

#### 5.2.3 人员徘徊识别
1. 手动框选徘徊区域，配置时长阈值（默认10分钟）；
2. ByteTrack跟踪区域内人员，统计停留/反复进出时长；
3. 时长超阈值向`warning_loitering`队列投递告警，人员离开超5分钟推送解除告警。

#### 5.2.4 人员聚集识别
1. 手动框选聚集区域，配置三级阈值（轻5/中10/紧20人）；
2. 实时统计区域内人员数，达到阈值且持续≥3分钟向`warning_gathering`队列投递告警；
3. 人员数变化导致等级变更时推送更新告警，人数低于轻度阈值且持续≥5分钟推送解除告警。

### 5.3 RabbitMQ分模块队列
#### 5.3.1 队列特性
- 所有队列/消息均配置持久化（`durable=true`/`delivery_mode=2`），避免消息丢失；
- 异步投递（aio-pika），不阻塞视频流识别流程；
- 投递失败自动重试（最多3次），消费失败重新入队（最多5次）。

#### 5.3.2 消费端规则
- 消费端仅在消息成功写入MySQL后发送ACK确认；
- 保证幂等性，重复消息不重复写入数据库；
- 消费日志包含`message_id`/`queue_name`，便于链路溯源。

## 六、工程规范
### 6.1 conda环境规范
- 项目根目录仅保留一份`environment.yml`，禁止冗余依赖；
- 新增依赖需本地验证兼容性，更新后备注用途并提交Git；
- 禁止手动修改环境依赖版本，依赖变更需标注版本号。

### 6.2 Git规范
#### 6.2.1 分支规则
- `main`：仅存放可稳定运行的代码，需测试验证后合并；
- `dev`：开发主分支，集成各功能分支；
- `feature/xxx`：功能分支（如`feature/rabbitmq_module_queue`）；
- `bugfix/xxx`：问题修复分支。

#### 6.2.2 提交规范
格式：`[模块名] 操作类型：简要描述`（操作类型：新增/修改/删除/修复/优化）
示例：
```
[视频流处理] 新增：RTSP流断连自动重连逻辑
[RabbitMQ] 修复：warning_absent队列消息投递重试失败问题
```

### 6.3 代码风格规范
- 遵循PEP8，行长度≤120字符，缩进4空格；
- 命名规则：模块/函数小写下划线，类大驼峰，常量全大写；
- 核心逻辑注释覆盖率≥30%，异常捕获需明确类型（禁止裸`except`）。

### 6.4 接口规范
- 接口路径：`/api/v1/[模块名]/[功能]`（如`/api/v1/video_source/add`）；
- 响应格式：统一包含`code`/`msg`/`data`/`request_id`；
- 入参需通过Pydantic模型校验，必填参数标注`...`。

### 6.5 数据库规范
- 仅使用SQLAlchemy ORM操作数据库，禁止原生SQL；
- 所有表包含`create_time`字段，核心字段添加唯一索引；
- 数据库操作需加事务控制，批量操作分批次执行。

## 七、测试说明
### 7.1 测试覆盖场景
- 功能测试：视频源配置、识别模块、队列投递/消费、告警存储；
- 边界测试：视频流断连、队列消息重复投递、识别阈值临界值；
- 异常测试：参数错误、模型加载失败、MQ连接异常；
- 性能测试：帧提取延迟≤1秒、单帧识别≤3秒、消息投递延迟≤500ms。

### 7.2 执行测试
```bash
# 执行全量测试
pytest test/ -v

# 执行指定模块测试
pytest test/test_mq.py -v
```
测试通过率需100%方可合并至`dev`分支。

## 八、部署说明
### 8.1 开发环境部署
参考「快速开始」步骤，本地部署即可，核心依赖：MySQL、RabbitMQ服务。

### 8.2 生产环境部署
1. 服务器安装conda、MySQL、RabbitMQ（建议Docker部署）；
2. 克隆项目，配置`.env`生产环境参数（关闭调试模式）；
3. 启动服务（推荐使用`supervisor`守护进程）：
   ```ini
   # supervisor配置示例（anomaly-detection.conf）
   [program:anomaly-detection]
   command=/root/miniconda3/envs/abnormal_detection/bin/python /opt/anomaly-detection-system/run.py
   directory=/opt/anomaly-detection-system
   autostart=true
   autorestart=true
   stderr_logfile=/var/log/anomaly-detection/error.log
   stdout_logfile=/var/log/anomaly-detection/out.log
   ```
4. 配置Nginx反向代理FastAPI接口（可选）。

## 九、常见问题
### 9.1 视频流解析失败
- 检查RTSP/HTTP-FLV地址是否正确，网络是否可达；
- 验证ffmpeg-python是否安装成功，执行`ffmpeg -version`确认；
- 查看`logs/`目录日志，定位流断连/权限问题。

### 9.2 RabbitMQ消息丢失
- 确认队列/消息已配置持久化；
- 检查消费端是否在写入数据库后发送ACK；
- 查看RabbitMQ管理界面（`http://ip:15672`），确认消息是否在死信队列。

### 9.3 识别耗时过长
- 降低视频帧分辨率（如720P）、减少检测类别；
- 若服务器有GPU，配置YOLOv12/GPU加速；
- 优化帧提取逻辑，避免重复预处理。

### 9.4 接口访问失败
- 检查FastAPI服务是否启动，端口是否开放；
- 验证`.env`中数据库配置是否正确；
- 查看`logs/`接口日志，定位参数/权限问题。

## 十、版本历史
| 版本号   | 发布时间 | 核心更新                     |
|----------|----------|------------------------------|
| v1.0.0   | 2026-03  | 初始版本，支持四大识别模块+分模块队列 |

## 十一、贡献指南
### 11.1 贡献流程
1. Fork 本项目到个人仓库
2. 从 `dev` 分支创建功能/修复分支：
   - 功能分支：`feature/模块名-功能名`
   - 修复分支：`bugfix/模块名-问题描述`
3. 按照项目代码规范、提交规范进行开发
4. 开发完成后执行全量测试，确保 `pytest` 通过率 100%
5. 提交 Pull Request 到本项目 `dev` 分支
6. 等待代码评审，评审通过后合并入库

### 11.2 提交规范
- 提交信息格式：`[模块名] 操作类型：简要描述`
- 操作类型仅限：**新增 / 修改 / 删除 / 修复 / 优化**
- 单次提交只包含一个功能点或一个问题修复
- 禁止包含无意义、不规范的提交信息

### 11.3 代码规范要求
- 遵循 PEP8 规范，命名统一、注释清晰、逻辑简洁
- 核心算法、队列操作、数据库事务必须添加注释
- 禁止使用裸 `except`，必须明确捕获异常类型
- 新功能必须配套编写单元测试用例

## 十二、许可证
本项目基于 **MIT License** 开源，可自由使用、修改、分发，但需保留原作者版权声明。
详细内容见项目根目录 `LICENSE` 文件。

## 十三、联系方式
- 项目维护：异常行为识别系统开发团队
- 问题反馈：提交 GitHub Issue
- 协作开发：Pull Request
- 技术交流：项目内部开发群

## 十四、致谢
- 感谢 YOLOv12、ByteTrack、PaddleOCR 开源社区提供高效视觉算法
- 感谢 FastAPI、RabbitMQ、SQLAlchemy 等优秀开源框架
- 感谢所有参与项目开发、测试、文档编写的成员

---
**本项目持续迭代更新，欢迎提交 Issue 与 PR 共同优化！**
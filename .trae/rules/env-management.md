# env-management
## 规则描述
1. 项目根目录必须维护唯一`environment.yml`，仅包含核心依赖，版本与需求一致（Python=3.11.5、FastAPI=0.104.1等），新增依赖需包含aio-pika=9.0+、tenacity=8.2.3+、ffmpeg-python=0.2.0+，禁止冗余依赖。
2. 所有开发/部署环境必须通过`conda env create -f environment.yml`创建，激活命令统一为`conda activate abnormal_detection`。
3. 新增依赖需先在本地验证兼容性（含分模块队列、视频流解析场景），更新`environment.yml`并备注用途（如aio-pika：异步RabbitMQ分模块队列投递），同步告知所有团队成员。
4. 禁止手动修改环境依赖版本，依赖变更需提交`environment.yml`至Git并标注版本号（如v1.0.0-新增-mq-deps）。
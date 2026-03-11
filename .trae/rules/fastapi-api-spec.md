# fastapi-api-spec
## 规则描述
1. 接口路径统一为`/api/v1/[模块名]/[功能]`（如`/api/v1/video_source/add`、`/api/v1/mq/queue/status`），版本号固定为v1。
2. 响应格式必须包含`code`（200/400/500）、`msg`、`data`、`request_id`，无业务数据时`data`为空对象。
3. 接口入参需通过Pydantic模型校验，必填参数标注`...`，非必填参数设置合理默认值；队列相关参数（如queue_name）需校验取值范围（warning_banner/absent/loitering/gathering）。
4. 所有接口需补充文档字符串，说明参数含义、返回值示例，保留FastAPI自动生成的Swagger文档（/docs），队列接口需补充队列状态、消息数等示例。
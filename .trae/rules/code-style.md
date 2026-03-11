# code-style
## 规则描述
1. 遵循PEP8规范，代码行长度≤120字符，缩进为4个空格，禁止使用制表符。
2. 命名规则：
   - 模块/包名：小写+下划线（如`video_source`、`mq_producer`）；
   - 类名：大驼峰（如`VideoStreamParser`、`BannerAlarmMessage`）；
   - 函数/变量名：小写+下划线（如`extract_video_frame`、`send_banner_alarm`）；
   - 常量：全大写+下划线（如`FRAME_RATE=10`、`WARNING_BANNER_QUEUE="warning_banner"`）。
3. 核心逻辑（如识别算法、分模块队列投递）必须加注释，注释覆盖率≥30%，注释需说明“做什么”而非“怎么做”。
4. 异常捕获必须明确（如`except cv2.error as e`、`except aio_pika.exceptions.AMQPError as e`），禁止裸`except`，捕获后需记录日志并返回标准化错误信息。
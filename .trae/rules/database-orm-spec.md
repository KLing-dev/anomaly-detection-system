# database-orm-spec
## 规则描述
1. 必须使用SQLAlchemy ORM操作数据库，禁止直接写原生SQL，模型类统一放在`db/models`目录。
2. 所有表需包含`create_time`字段（默认当前时间），核心字段（如`source_id`、`person_id`）添加唯一索引；t_alarm表必须新增`queue_name`字段（VARCHAR(50)），记录告警所属分模块队列名称。
3. 提供`init_db.py`脚本，支持一键创建库表（含queue_name字段）、插入测试数据，脚本需包含异常处理（如库已存在时跳过）。
4. 数据库操作需加事务控制，批量插入/更新需分批次执行，避免锁表；消费RabbitMQ消息后写入数据库需原子提交，仅提交成功后发送ACK；查询需添加合理条件，禁止全表扫描。
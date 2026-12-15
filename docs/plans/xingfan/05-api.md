# 05 · HTTP API 与事件协议草案

[返回需求文档](../2026-12-15-xingfan-agent-design.md) · [执行状态](04-runtime.md) · [页面交互](06-workbench.md)

本页以现有路由为兼容基线。新增 API、字段、路径与响应是评审建议，不表示服务器已经支持。示例 ID 和事件均为合成数据。

## 不破坏现有调用

[工作台路由](../../../src/app/api/routers/workbench.py)的 `POST /api/chat/stream` 继续服务即时问数。沿用 question、store_id、mode、context、force_demo 及原有 SSE 事件。保留 [sse.ts](../../../frontend/src/lib/sse.ts) 对 complete.status 和 context 的读取。v1.0 在既有模式外增加可选 Pi 运行路径，实际引擎在运行摘要中显示。

[补货路由](../../../src/app/api/routers/plans.py)继续使用 `GET /api/plans/{store}?plan=...` 查看历史，`POST /api/plans/{store}` 携带 plan、version、action 执行 save、submit、return、approve 或 cancel。新任务与手工操作走同一状态迁移。已有单据接口不得接受模型自报的角色、审批意见来源或越权店铺。

## Full 持久任务接口

统一前缀为 `/api`。账号模式沿用 Bearer 会话。在所有入口按身份检查店铺及对象范围。新建和变更命令携带 Idempotency-Key。相同授权主体、店铺、动作与键的相同内容返回原回执，不同内容返回 409。版本检查先于新写入，重复命令先在已授权范围内查原回执。

| 方法与路径 | 必要输入 | 结果与约束 |
| --- | --- | --- |
| POST /tasks | store_id、goal、mode、scope、requested_actions | 202，返回 task_id、version、state、last_seq。初始授权尚未确认时不能自动送审 |
| GET /tasks | store_id，可选状态、日期和 cursor | 200，仅返回有权查看的任务摘要和下一页游标 |
| GET /tasks/{id} | 任务 ID | 200，返回目标、进度、阻塞原因、单据引用、可用动作和 last_seq |
| GET /tasks/{id}/events | Last-Event-ID 或首次订阅时的 after | 200，按任务序列返回 text/event-stream，仅读取事件 |
| POST /tasks/{id}/inputs | expected_version、字段、来源和批次 | 202，补充信息需重新核验后才能继续 |
| POST /tasks/{id}/grants | expected_version、scope、actions、max_units_per_sku、max_amount_cents、currency、expires_at | 201，返回 grant_id 和授权摘要。超出本人权限直接拒绝 |
| POST /tasks/{id}/grants/{grant_id}/revoke | expected_version、reason | 200，停止后续代办写入，不撤销已有回执 |
| POST /tasks/{id}/cancel | expected_version、reason | 200，返回取消状态和已发生的业务动作。单据取消仍走原单据接口 |
| POST /tasks/{id}/retry | expected_version、目标步骤 | 202，终态任务产生关联新任务。审批恢复由已提交的单据事件驱动，无需浏览器重发 |
| GET /runs/{id}/trace | Run ID | 200，返回经权限裁剪的步骤、用量和证据索引，不返回密钥或模型私有消息 |

### 示例一：委托创建草稿

```json
{
  "store_id": "store_001",
  "goal": "查近7天抖音热销款的缺货风险，生成补货草稿",
  "mode": "collaborative",
  "scope": {"period": "近7天", "channel": "抖音小店"},
  "requested_actions": ["investigate", "create_draft"]
}
```

建议模式值为 read_only、collaborative、authorized。请求文本可用于本次解析，持久历史默认只留结构化目标和脱敏摘要。选择 authorized 只表示申请授权，服务端必须收到有权用户的确认。任务 DTO 不接收 api_key、base_url、actor、role 或任意 SQL。

```json
{"task_id":"T103","version":1,"state":"queued","last_seq":1}
```

### 示例二：审批前刷新页面

先读取详情和 last_seq，再从该序号之后续读。如详情返回 16，事件流从 17 开始。多设备以服务端版本为准，事件 ID 按任务递增，和单据版本无关。

```text
id: 17
event: task.step
data: {"task_id":"T103","seq":17,"run_id":"R2","kind":"inventory_verified","evidence_id":"E9","sku":"P103","suggested":60}

id: 18
event: task.state
data: {"task_id":"T103","seq":18,"run_id":"R2","state":"waiting_submit","version":4,"plan":"PL103","plan_version":1}

```

- 每条事件包含任务 ID 和 seq，对应 SSE id。相同或更小序号丢弃，发现缺口先补读。Last-Event-ID 优先于 after。历史超过保留窗口时返回 410，重新读取详情与最新游标。
- 事件类别建议为 task.state、task.step、task.usage、task.warning 和 task.end。子 Run 结束只记一步，任务终态由 task.end 唯一标识。等待状态可断开连接，重连只读取，不触发任务。
- 服务端在新订阅、续读和敏感事件发出前检查授权。浏览器切店、登出或会话过期时关闭订阅并清除旧店结果。401 重新登录，403 不自动重试。

## 其他能力的最小接口

| 能力 | 拟议接口 | 关键规则 |
| --- | --- | --- |
| 数据导入 | POST /supply-batches/preview，POST /supply-batches/{id}/activate | 先返回批次摘要与错误行，启用时核对摘要和店铺。无效批次不能覆盖当前批次 |
| 知识与记忆 | GET /knowledge/search，POST /memories/{id}/review | 检索带店铺与引用范围。确认、修改、驳回或失效需预期版本与理由 |
| 评测 | POST /experiments，GET /experiments/{id} | 指定数据集、模式、版本、配置摘要和预算。默认不付费。返回计划数、已运行数与逐题证据 |
| 改进 | POST /candidates，POST /candidates/{id}/review，POST /releases/{id}/rollback | 固定基线、差异摘要、报告和店铺。发布时比较当前版本，过期强制重测 |

## 冲突与失败

错误体建议使用 code、message、retryable、request_id 和允许公开的 current_version。示例错误码 PLAN_STALE 表示单据版本变化，客户端应展示差异。400 输入格式错误，401 未登录，403 无权限，404 对象不可见或不存在，409 状态冲突，422 业务字段不完整，429 请求过频，503 依赖不可用。已接受任务中的业务失败通过任务事件说明。写入请求丢失响应时先核对原回执，禁止更换键盲目重发。

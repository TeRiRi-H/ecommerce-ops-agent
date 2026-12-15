# 03 · 数据库与核心实体

[返回需求文档](../2026-12-15-xingfan-agent-design.md) · [任务状态](04-runtime.md) · [接口约定](05-api.md)

以下为 Full 的逻辑模型，字段列出跨模块必需信息。数据库迁移、索引基准和保留期限需在开发前复核。示例中的 ID 为便于阅读的短名。

## 关联关系

```mermaid
erDiagram
    STORE ||--o{ TASK : scopes
    TASK ||--o{ RUN : executes
    RUN ||--o{ RUN : delegates
    TASK ||--o{ TASK_EVENT : orders
    RUN ||--o{ CHECKPOINT : saves
    TASK ||--o{ GRANT_RECORD : authorizes
    TASK ||--o{ ACTION_RECEIPT : records
    TASK o|--o{ PLAN : originates
    PLAN ||--|{ PLAN_REVISION : versions
    PLAN_REVISION ||--|{ PLAN_LINE : contains
    SUPPLY_BATCH ||--o{ PURCHASE_LINE : includes
    SUPPLY_BATCH o|--o{ PLAN_REVISION : supports
    EVAL_RUN ||--o{ CASE_RESULT : scores
    CANDIDATE ||--o{ EVAL_RUN : validates
```

## 跨表不变量

- 业务对象绑定 `space` 和 `store_id`。所有跨表关系都核对这两个值，取历史记录时重新检查当前授权。单个全局 ID 不能作为访问凭据。
- 金额用整数分和币种，数量用件，箱规用件/箱，整箱后再检查额度。未知价格与确认为零的值分开。事件存 UTC 时刻，经营日期使用店铺时区并显示数据截止日。
- 变更记录追加版本，状态更新使用预期版本。任务版本、审批单版本、技能版本与事件序号独立。业务版本只在对应状态变更时增加，心跳不产生新版本。
- 采购快照由来源、批次 ID、截止时刻及覆盖范围共同确定。DuckDB 只承担受控分析，不能作为恢复审批状态的来源。

## 核心表建议

| 表 | 关键字段 | 一致性要求 |
| --- | --- | --- |
| tasks | task_id、owner_id、goal、mode、state、version、snapshot_id、policy_version、budget、last_seq | 目标为结构化条件，写入命令按版本检查。以店铺、状态、更新时间查询 |
| runs | run_id、task_id、parent_run_id、resume_of、agent_role、engine、model_binding、skill_versions、status、stop_reason | 父子属于同一任务。恢复另建 Run，保留原记录 |
| task_events | task_id、seq、run_id、kind、payload、occurred_at | task_id 与 seq 唯一。并行子任务共享任务级顺序，按序号续读 |
| checkpoints | checkpoint_id、task_id、run_id、step_id、completed_refs、pending_action、snapshot_id、remaining_budget | 只引用已提交的结果，恢复读取最新有效检查点 |
| task_grants | grant_id、task_id、actor_id、actions、sku_scope、max_units_per_sku、max_amount_cents、expires_at、revoked_at | 授权记录不可扩权，撤销或到期立即禁止新代办动作 |
| action_receipts | action_id、task_id、action、request_hash、plan_id、plan_version、state、charged_cents | 同一业务动作跨重试唯一，相同标识不同参数返回冲突。未知结果先查原单 |
| plans、plan_revisions、plan_lines | plan_id、owner_id、source_task_id、source_run_id、version、status、actor_id、batch_id、product_id、net、suggested、quantity、unit_price_cents | 同店至多一张未结单，单号和修订版本唯一。每版保留完整商品、参数及人工改量，审批只针对指定版本 |
| supply_batches、purchase_lines | batch_id、source、file_digest、as_of、coverage、supplier_id、order_id、line_no、product_id、ordered、received、cancelled、eta | 批次内采购单行唯一，已收加取消不超过订购数。入库明细与累计已收量只核对一次 |
| supplier_terms | batch_id、supplier_id、product_id、pack、minimum_order、lead_days、unit_price_cents、currency、valid_until | 报价有效且单位一致才能校验金额。多供货方要求确认本次供货方 |
| task_outbox | event_id、destination、state、attempts、next_attempt_at | 事件与业务变更一起提交，投递按目的地去重。队列可以重建 |
| usage_records | attempt_id、run_id、model_id、tokens_in、tokens_out、price_version、estimated_cost、currency | 每次尝试单独计数，价格未知记空。模型费与采购款分账 |

### 资料、记忆和改进

文档版本记录文档 ID、版本、授权范围、段落和生效日期，向量引用对应段落。记忆候选记录对象、证据、确认人、有效期、被替换版本与状态。检索先过滤权限、状态和时间，再合并全文与向量结果。删除来源需阻止失效记忆继续参与计算。

评测样本按 `dataset_version + case_id` 定位，记录场景族、集合归属、快照与参考规则。报告保存运行配置摘要和每题的证据引用。候选记录基础版本、允许的差异、内容摘要与独立验收报告。发布时在同一事务比较当前版本和报告绑定，更新单店生效指针并追加审批日志。回滚也追加日志。

## 一次送审的事务

1. 读取动作回执。已成功的相同请求返回原结果，不再次提交。若内容摘要不同，返回冲突。
2. 锁定任务、授权和单据，重新检查委托人权限、单号、版本、采购批次、库存和额度。两位操作者并发修改时仅一个匹配预期版本。
3. 在同一业务事务内追加待审批版本、记入额度、写回执、更新任务状态并追加事件及待投递记录。任一步失败则整体回滚。
4. 提交后由投递进程唤醒后续任务。若回执丢失，恢复时查询原动作。不能把超时等同于提交失败。

## 现有数据与上线核对

Demo 继续使用 [SQLite 账号与单据事件](../../../src/app/services/accounts.py)。Full 首次创建独立业务库，默认不迁移演示身份、会话或密钥。迁移已有正式单据时先备份，在隔离库内按版本顺序导入，核对每店单据数、各版商品数量、创建人与未结单数。历史记录缺少采购批次时标为“未提供”，不能补成零在途。核对失败不切换写入源。

# 星帆 API 参考手册

[英文入口](../README.en.md) · [架构与时序](architecture.md) · [部署手册](../DEPLOY.md) · [v1.6 交付报告](v1.6.md)

所有接口均挂载在 `/api` 前缀下。Full 模式使用 `Authorization: Bearer <token>` 校验身份与店铺授权；写入命令必须携带 `Idempotency-Key` 请求头（同键异文返回 `409`）。

## 1. 角色与能力矩阵（Full 模式）

| 角色 | 能力集合 | 边界说明 |
| --- | --- | --- |
| `operator` | `read`, `create`, `control` | 发起、取消、重试本人任务与补货草稿；禁止自批或发布策略 |
| `reviewer` | `read`, `review_memory` | 审批/退回补货单，启用或确认制度与记忆；无权配置模型或发布 RSI |
| `maintainer` | `read`, `inspect`, `configure`, `evaluate`, `propose_improvement` | 配置模型、查看完整 Trace、运行基准、提出 RSI 候选；**禁止发布 RSI** |
| `publisher` | `read`, `inspect`, `publish_improvement` | 审批发布、驳回与回滚单店 RSI 候选；**禁止提出候选**（提案与发布分离） |
| `admin` | 全部能力 | 仅用于受控管理/演练环境 |

公开预览（`mode="preview"`）仅开放只读查询、本地规则问数与四场景回放，禁止调用 `engine="pi"`、个人付费 Key 或任何共享写入接口。

## 2. 主要端点一览

| 领域 | 方法与路径 | 权限 / 关键参数 | 返回说明 |
| --- | --- | --- | --- |
| 健康与店铺 | `GET /api/health`、`GET /api/stores` | 公开或已登录 | 服务健康、Pi 启用状态、授权店铺与最新日期 |
| 即时问数 SSE | `POST /api/chat/stream` | `mode: generate\|agent`, `engine: auto\|pi` | SSE 流式输出；`preview` 下 `pi` 返回 `403`，忽略个人 Key |
| 公开四场景 | `GET /api/demo/scenarios?store_id=...` | 读权限（公开只读） | 返回 4 个场景、`provenance`、`data_date`、`paid_calls: 0` |
| 任务中心 | `POST /api/tasks`、`GET /api/tasks`、`GET /api/tasks/{tid}` | Full `create`/`read` + `Idempotency-Key` | 创建返回 `202`；详情含 `runs`、`usage`、`actions` |
| 任务续读 | `GET /api/tasks/{tid}/events?after=N` | 支持 `Last-Event-ID`（优先） | 游标过期/越界返回 `410`，失权返回 `403` |
| 补货与授权 | `POST /api/tasks/{tid}/grants`、`/plan`、`/supply` | `operator` / `reviewer` + `expected_version` | 同事务写单据、回执、额度和 outbox |
| 采购批次 | `/api/supply-batches` | 预览 / 启用分离 | 错误行不替换活动批次 |
| 知识与记忆 | `GET /api/knowledge/{store}`、`POST /preview`、`/activate`、`/search`、`/review` | 读 / 建 / 审分离 | 仅返回本店有效且未过期引用 |
| 评测清单 | `GET /api/evaluation/manifest` | 读权限 | 10 类 150 题分布、split 统计、SHA256 digest 与污染校验 |
| 运行基准 | `POST /api/evaluation/run` | Demo 只读；Full 需 `evaluate` | 运行免 Key `xingfan` 基准并返回逐题结果与 P50/P95 |
| 本地 Trace | `GET /api/evaluation/traces/{task_id}` | Demo 限 `team`/`simple`；Full 验店 | 返回脱敏 `timing`（wall/active/wait）、`cost`、`runs`、`approvals_and_recovery` |
| 人工复核 | `POST /api/evaluation/reviews` | Full `evaluate` + `Idempotency-Key` | 记录人工复核处置，保留原始程序判定 |
| RSI 对比 | `GET /api/improvement/{store}` | Demo 返回合成回放；Full 需 `inspect` | 返回店铺版本指针、历史发布与候选列表 |
| RSI 提案/评测 | `POST /api/improvement/{store}/candidates`、`/{cid}/evaluate` | `propose_improvement` / `evaluate` | 校验 dev-only、安全策略、旧 16 题 + holdout 门禁 |
| RSI 发布/回滚 | `POST /api/improvement/{store}/candidates/{cid}/publish`、`/reject`、`/rollback` | `publish_improvement` + `expected_version` | 乐观锁单店切换或追加回滚记录 |

## 3. 错误码规范

| HTTP 状态 | 典型场景 | 返回示例 |
| --- | --- | --- |
| `401` | 会话过期或未登录 Full 账号 | `{"detail": "请登录工作台"}` |
| `403` | 跨店访问、预览调 `pi`、维护者尝试发布 RSI | `{"detail": "当前身份没有该权限"}` |
| `409` | 乐观锁版本冲突、同 `Idempotency-Key` 异文、测后改内容 | `{"detail": "店铺版本冲突：期望 v0，当前 v1"}` |
| `410` | 任务事件 SSE 游标失效，需重读详情 | `{"detail": "请重新读取详情"}` |
| `422` | 未知字段、缺失必填项、候选触碰禁用策略 | `{"detail": "候选违反安全边界：禁止将未知在途当作 0"}` |
| `503` | 知识库开关关闭或依赖不可用 | `{"detail": "知识库已停用"}` |

## 4. 旧端点兼容性

原有 `/api/eval/cases`、`/api/eval/run`、`/api/plans/{store}`、`/api/chat/stream` 均保持向后兼容合同。

# 星帆系统架构与核心时序图

[英文入口](../README.en.md) · [在线演示](https://ops.teririh.icu/) · [API 参考](api.md) · [部署手册](../DEPLOY.md) · [v1.6 交付报告](v1.6.md) · [最终验证记录](final-verification.md)

## 1. 分层架构与运行边界

```mermaid
flowchart TB
  subgraph Client["Next.js 16 前端（同一套身份与任务详情）"]
    Ask["智能工作台 (ask)"]
    Demo["公开场景演示 (demo, 6 场景)"]
    Ops["经营概览 / 补货 / 日报"]
    Tasks["任务中心 & RunTrace"]
    KB["制度与记忆"]
    Eval["EvalDrawer / 150 基准 / RSI Compare"]
    ExtUI["CRM / 营销收件箱 / React Flow 画布 / 开发者中心"]
  end

  subgraph Edge["FastAPI 后端（/api）"]
    WB["workbench.py (SSE + 六场景只读)"]
    TK["tasks.py (幂等命令 + 续读 SSE)"]
    SP["supply.py / plans.py"]
    KN["knowledge.py"]
    EV["evaluation.py"]
    IM["improvement.py"]
    ExtAPI["crm / multi_agent / workflows / campaigns / lab / advanced"]
  end

  subgraph Runtime["隔离执行与控制层"]
    Harness["Python Harness (授权 / 预算 / 核验)"]
    Pi["Pi Runtime (Node.js 私有管道，仅提议工具)"]
    Sup["Supervisor & Declarative Skills"]
    ERP["ERP Read-only MCP Server (stdio)"]
    Scorer["Xingfan-Eval 独立评分器"]
    RSI["受控 RSI 门禁 (仅改 Skill/Prompt 文本)"]
  end

  subgraph Storage["按 Profile 隔离的存储与中间件"]
    Duck["DuckDB 沙箱 (只读分析副本)"]
    SQLite["SQLite (Demo 本地单据)"]
    PG["PostgreSQL + pgvector (Full 权威库, rev 1..10)"]
    Redis["Redis (唤醒 / 旁路缓存 / 限流)"]
    MQ["RabbitMQ (domain_outbox Topic)"]
    MinIO["MinIO (私有制度对象)"]
    OTLP["可选 OTLP / 观测接收端 (默认关闭)"]
    Mem["隔离内存态展示存储 (v1.4–v2.3 src/app/modules/*)"]
  end

  Client --> Edge
  Edge --> Harness
  Harness --> Pi
  Harness --> Sup
  Harness --> ERP
  Harness --> Duck
  WB --> SQLite
  TK --> PG
  SP --> PG
  KN --> PG
  KN --> MinIO
  KN --> MQ
  TK --> Redis
  EV --> Scorer
  EV --> PG
  IM --> RSI
  IM --> PG
  EV -.脱敏白名单导出.-> OTLP
  ExtAPI --> Mem
```

## 2. 从问数、补货授权、Worker 重启恢复到 RSI 闭环时序

```mermaid
sequenceDiagram
  actor Op as 运营 (operator)
  actor Rev as 主管 (reviewer)
  actor Maint as 维护者 (maintainer)
  actor Pub as 发布人 (publisher)
  participant API as FastAPI /api
  participant PG as PostgreSQL (Full)
  participant W as Worker
  participant MCP as ERP MCP (只读)
  participant Eval as Xingfan-Eval / RSI

  Op->>API: POST /api/tasks (Idempotency-Key)
  API->>PG: 写入 tasks + budgets + events + outbox
  W->>PG: 按租约领取 task (FOR UPDATE SKIP LOCKED)
  W->>MCP: 查询热销 SKU 有效在途与采购条款
  MCP-->>W: 返回在途/箱规/起订量 (缺字段则 waiting_supply)
  W->>PG: 同事务写草稿、回执、扣额与 checkpoints
  Op->>API: 提交人工或显式授权送审
  API->>PG: 校验授权版本、件数与分价，置 waiting_approval
  Note over W,PG: 模拟 Worker 重启与重复事件投递
  Rev->>API: 批准单据 (仅人类主管可执行)
  API->>PG: 写入审批版本并投递唤醒
  W->>PG: 核对 action_key 回执与租约，跳过重复动作
  W->>PG: 恢复复盘并记录 Trace (wall / active / wait)
  Maint->>Eval: 基于 prompt_skill_gap 提出单对象文本候选
  Eval->>Eval: 跑旧 16 题基线 + 隔离 holdout 门禁
  Pub->>API: 核准单店 publish (expected_version 乐观锁)
  API->>PG: 仅切换 store_001 指针，store_002 与历史不变
```

## 3. 安全与隔离不变量

- **Preview 访客**：`engine="pi"` 返回 `403`，忽略任何 `X-LLM-API-Key` / `api_key`，仅走本地规则且零共享写入。
- **Pi 子进程**：无数据库凭据、无任意 SQL、无终端、无写单或审批能力；所有工具提议经 `sql_guard` 与 `Harness` 复核。
- **Full 与 Demo 隔离**：`docker-compose.yml` 通过 `demo` / `full` / `advanced` Profiles 与独立卷隔离。
- **Trace 与导出**：仅允许白名单脱敏字段，未知价格或用量标记 `unknown`（`null`），外部观测默认关闭且故障不影响业务。

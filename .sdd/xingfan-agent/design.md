# 星帆运营 Agent 技术方案

[需求](requirements.md) · [技术方案](design.md) · [实施计划](plan.md) · [任务清单](tasks.md) · [PRD v0.8](../../docs/plans/2026-12-15-xingfan-agent-design.md) · [原路线图](../../docs/superpowers/plans/2026-12-15-xingfan-releases.md)

2026-12-15 · 草案。扫描范围为 `ecommerce-ops-agent` 的 Web、Python 服务、测试、部署与评测入口。现状以 `09b3b8e` 为准，工作区差异单列。沿用[架构图](../../docs/plans/xingfan/01-architecture.md)、[模块表](../../docs/plans/xingfan/02-modules.md)、[实体图](../../docs/plans/xingfan/03-data.md)、[执行时序](../../docs/plans/xingfan/04-runtime.md)、[协议草案](../../docs/plans/xingfan/05-api.md)和[页面稿](../../docs/plans/xingfan/06-workbench.md)。下文 DES 为开发建议。

## 1. 应用边界与代码证据

现有调用从 Next.js 到 FastAPI，再到店铺隔离的 DuckDB 查询或 SQLite 单据事务。命令行评测直接调用 Python 服务。未发现这条链路依赖工作区其他仓库。没有单独的仓库级 CONTRIBUTING 或已有 .sdd 包。前端开发前按 `frontend/AGENTS.md` 读取随安装版本提供的 Next.js 指南。

| ID | 仓库相对路径与符号 | 已确认行为与设计影响 | 置信度 |
| --- | --- | --- | --- |
| E01 | `server.py` 的 `include_router`、`src/app/api/lifespan.py` 的 `lifespan` | 工作台与计划挂在 /api，配置 db 另启 /v1/api 与旧图服务。新增 Full 持久化要验证不会意外打开另一套路由 | 高，启动条件可读 |
| E02 | `frontend/src/app/page.tsx` 的 `view`、`frontend/src/lib/sse.ts` 的 `streamWorkbenchSSE`、`applyEvent` | 首页初值 overview。POST 带可选个人模型头，解析 event/data 和 complete.status/context，未读 SSE id。续读需新客户端 | 高，初值和解析分支明确 |
| E03 | `src/app/api/routers/workbench.py` 的 `stream_workbench_chat`、`WorkbenchChatRequest` | 校验店铺，agent 走 run_tools，其余走 run_agent_stream。个人 Key 可来自请求或头。仅靠 demo_mode_only 不足以禁止个人 Key，公开场景要独立阻断付费入口 | 高，凭据优先级明确 |
| E04 | `src/app/services/tool_agent.py` 的 `validate`、`execute_tool`、`model_steps`、`run_tools` | 解析条件、校验参数、回传前五行观察、拼接回答。模型循环限制 4 轮、3 工具和一次修正。核验必须读取服务端完整结果 | 高，循环和切片可见 |
| E05 | `src/app/services/agent_runner.py` 的 `_detect_demo_sql` 与 `src/app/services/agent_eval.py` 的 `check` | 热销按名称、类目、库存分组，参考题仅按名称分组。两者都可能遗漏同名不同 ID，金额相同的榜尾未规定次序 | 高，逐项核读 SQL |
| E06 | `src/app/services/diagnosis.py` 的 `INVENTORY_SQL`、`reconcile` 和 `src/app/services/sql_guard.py` 的 `_enforce_limit` | 库存有商品 ID 和全店七日销量，旧建议按三天。渠道和明细按分对账。无显式 LIMIT 默认 100，最大 200。原始预警结果可能截断 | 高，SQL 和限行分支明确 |
| E07 | `src/app/services/accounts.py` 的 `initialize`、`current_user`、`User.check` | SQLite 会话、店铺和 plan_events。生产无账号时为预览，开发演示支持角色切换。现有二角色不足以表示发布和技术管理权限 | 高，身份分支明确 |
| E08 | `src/app/api/routers/plans.py` 的 `change` 与 `frontend/src/components/Restock.tsx` 的 `Editor.act` | 客户端发送整份快照与数量，服务端重算，BEGIN IMMEDIATE 后检查单号、版本、创建人与审批人。任务命中子集和人工整表合同需分别适配 | 高，前后端交叉核对 |
| E09 | `src/app/services/skills_registry.py` 的 `OpsSkill`、`get_skill_by_id` 与 `src/app/api/routers/workbench.py` 的 `list_skills` | 已有适用条件、工具、完成标准和技能目录。可保留 ID 增加内容版本与按需加载 | 高，字段定义可查 |
| E10 | `src/app/services/agent_eval.py` 的 `CASES`、`evaluate_case`、`src/app/services/eval_suite.py` 的 `run_eval_suite`、`scripts/evaluate_agent.py` 的 `exercise_repair` | CLI 固定快照、14 道取数和 2 道澄清，另有故障注入与工作台规则套件。各自计数，不能直接相加作为新集成绩 | 高，案例和执行入口明确 |
| E11 | `docker-compose.yml` 的 services、`.github/workflows/ci.yaml` 的 backend-tests 与 frontend-build、`frontend/package.json` 的 scripts、`pyproject.toml` 的 dependencies | Compose 只启动前后端。CI 通过 requirements.txt 安装并跑 pytest，Node 20 做类型检查与构建。源码依赖有 psycopg，前端无 Playwright 测试依赖。Pi 要独立锁环境 | 高，配置核读，未运行部署 |
| E12 | 本机 `src/app/services/replenishment.py` 的 `Policy.quote`、`src/app/services/accounts.py` 的 plan_quotes、`src/app/services/sql_guard.py` 的 _QUERY_TIMEOUT_SEC | 本机已有试算、报价附表与查询中断改动。试算默认在途 0、箱规 1，不能证明采购数据完整。先评审差异再复用 | 高，工作树对照 HEAD，未入基线 |

在 `src`、`frontend/src`、`tests`、`server.py`、构建清单与 Compose 中未找到已接通的 Pi Agent Core、ERP MCP Client、task_events、task_outbox、pgvector 或 Langfuse 业务链。该结论置信度中，仅覆盖本仓库上述范围。新增依赖与文件位置先由 TASK-001 验证，外部部署情况未知。

## 2. 决策与需求追踪

| ID | 对应需求 | 设计与取舍 | 证据 / 验证 |
| --- | --- | --- | --- |
| DES-001 | REQ-001、NFR-001、NFR-004 | 首页切为工作台，保留独立经营入口。以店铺和页面保存筛选与返回位置，切店终止旧订阅并丢弃迟到结果，避免重发请求 | E02 · V16 |
| DES-002 | REQ-002 | 服务端固定日期与范围，按店铺和 ID 核验完整清单，参考查询独立计算。拒绝仅按名称匹配或按模型摘要推断无库存风险 | E04–E06 · V04、V05 |
| DES-003 | REQ-003、NFR-001、NFR-002、NFR-004 | 独立 Pi Runtime 负责循环，Python Harness 统一授权和验收。保留原引擎作对照，新增进程故障可单独隔离 | E01、E03、E04、E11 · V01、V09 |
| DES-004 | REQ-004、REQ-006、NFR-002 | 版本化目录和角色绑定，父任务原子预留预算，多 Agent 增加的成本由任务预算约束。简单问数跳过委派 | E04、E09 · V03、V23、V24 |
| DES-005 | REQ-005、NFR-001、NFR-003 | Full 引入任务、角色能力、Worker、事件与检查点。PostgreSQL 保存状态，Redis 唤醒。增加持久化成本以保证重启可恢复 | E01–E03、E07 · V17、V11 |
| DES-006 | REQ-007、NFR-001 | 自研只读 ERP MCP，分离导入管理和工具查询。一次任务钉住单一来源，异常时接受部分结果，避免混入沙箱 | E04、E06、E11 · V02、V08 |
| DES-007 | REQ-008、REQ-009、NFR-001、NFR-003 | 受托范围与完整快照分离，确定性试算后才校验整单授权，人工批准。增加逐版核验以保留可复算性 | E06–E08、E12 · V06、V07、V19–V21 |
| DES-008 | REQ-010、NFR-002、NFR-003、NFR-004 | 单据、扣额、回执和待投递事件同事务，投递允许重复，写入按动作去重。保留人工处理通路 | E07、E08 · V10–V12、V18、V22、V25 |
| DES-009 | REQ-011、NFR-001 | 在授权范围和有效期内做全文与向量检索，候选显式确认，业务事实优先。检索缺失不影响既有取数 | E04、E07 · V13 |
| DES-010 | REQ-012、REQ-015、NFR-001、NFR-002、NFR-004 | 先记本地证据再异步导出，独立评分器与人工复核分开保存。外部平台故障只影响投递 | E04、E10 · V26–V31 |
| DES-011 | REQ-013、NFR-001、NFR-004 | 仅可变更单个 Prompt 或 Skill 的业务文本。候选、报告与生效指针分开，发布前比较当前基线 | E09、E10 · V14、V15 |
| DES-012 | REQ-014、NFR-001、NFR-003、NFR-004 | Demo、Full 隔离配置，Benchmark 独立进程。把真实付费实验放到显式启用的作业 | E01、E03、E10、E11 · V32–V35 |

## 3. 跨应用调用和契约

沿用模块表的拟建目录。依赖方向为 Web → FastAPI 或 Worker → 应用服务 → 业务规则、工具端口与存储。Pi 返回提议，Harness 在本地执行后回传观察。Pi 无业务库凭据和直接审批能力。回调按 run_id、call_id 及短期授权关联，超时与取消后拒绝迟到提议。建议内部 HTTP 流，实施前验证取消、背压、身份校验与 SDK 兼容性。避免 Worker 等待浏览器连接或令 Pi 自行重入任务 API。

| 变更与顺序 | 相似实现及复用 | 差异和兼容边界 |
| --- | --- | --- |
| v1.0 即时问数及 Pi 适配 | E03 的 stream_workbench_chat、E04 的 validate 和 E02 的 applyEvent | 保留 POST /api/chat/stream 的 mode、context、force_demo 和 complete。引擎选择另设白名单，不能把 pi 作为未识别 mode 传给原 else。Pi 输出只含产品事件 |
| v1.1 任务、模型、技能与事件 | E02 的 streamWorkbenchSSE、E07 的 User.check、E09 的 list_skills | 新 POST /api/tasks 返回 202，详情带 last_seq。GET /api/tasks/{id}/events 单独解析 id。模型绑定和技能变更需管理权限与版本，持久任务拒绝个人密钥和自报角色 |
| v1.2 批次、授权、补货和恢复 | E08 的 change、E07 的 current_user、E04 的 execute_tool | 新 /api/supply-batches 预览与启用、/api/tasks/{id}/grants 确认与撤销。保留 /api/plans/{store} 人工版本约束。MCP 无同类已接通实现，先验证发现、Schema 和故障契约 |
| v1.3–v1.5 知识、实验、候选 | E07 的 User.check、E08 的 change、E10 的 run_eval_suite | 按协议草案新增 search、review、experiments、rollback 等操作，分别校验读、确认、运行、发布权限。旧 /api/eval/run 维持规则模式 |

新命令按授权主体、空间、店铺、动作、Idempotency-Key 查重。先鉴权再查原回执，同键不同请求摘要返回 409。新写入再校验 expected_version。401 重新登录，403 停止，409 展示差异，422 补字段，503 标出缺失依赖。旧单据请求继续按原合同返回冲突，不将旧请求强制改为携带新键。

任务流 Last-Event-ID 优先于 after。读到序号缺口时先补读，过期返回 410 并重取详情。只在授权有效时发送敏感事件。单个子 Run 的结束不关闭任务。task.end 每个终态一次，历史回看不调模型。任务、单据、技能版本和事件序号分别维护。

## 4. 业务与恢复细则

1. **调查**。以店铺最新完整日及前六日对比前七日。核对渠道差额与全店差额。按支付明细销售额降序、商品 ID 升序取渠道前十。用同一快照按候选 ID 定向查库存，逐个区分正常、预警与缺失。即使有 101 款预警也不能从第一页推断未命中。缺项附具体 ID，已核实的空集不建单。
2. **采购**。导入按空间、店铺、文件摘要与批次管理，预览检查 SKU、单位、覆盖范围和重复采购行。启用后绑定来源、截止时间和报价版本。期内确认在途只计订购减已收减取消，收货明细用于核对。超期、未知和期外分列。断线保留前序销售结论。
3. **试算**。预警款净需为 max(0, 安全缺口 + 向上取整(全店七日销量 × 备货天数 / 7) − 有效在途)。正值先满足起订量再整箱向上取整。零销量不推算断货日。缺采购证明时仅允许试算。保留全店核验快照和任务命中清单，人工旧接口整表校验不变，任务版只保存命中明细，非命中行禁止代办写入。
4. **风险**。L0 只读，L1 明确委托可撤销写入，L2 人工确认或仅限已授权的本任务送审，L3 外部动作关闭，L4 拒绝且审计。服务端复核授权范围、有效期、主体、快照、版本、店铺硬限制与累计额度，按 SKU 合并最终数量，按分计价。不得拆单规避。
5. **事务**。先查动作回执，再按固定顺序锁任务、授权和单据并复查回执，唯一约束兜底。原子写入修订、扣额、回执、任务事件与 outbox。建单与送审动作键分离，跨 Run 保持稳定。回执未知先核单，仍不明转 waiting_input。模型切换不得重放写操作。
6. **恢复**。queued 领取后 running。缺资料等待输入，草稿 waiting_submit，送审 waiting_approval。退回撤销旧版本适用资格，通过后才重新排队复盘。检查点保存步骤证据、版本、剩余预算和待办。租约过期后由新 Run 带 resume_of 恢复，旧执行者不可提交。取消不撤销历史单。终态 partial 重试创建关联任务，禁用的绑定不得恢复执行。

## 5. 数据、验证与发布

- **分阶段持久化**。v1.0 记录脱敏运行摘要。v1.1 在独立 Full 库增加任务、Run、事件、检查点、租约、预算和 outbox。v1.2 增加采购批次、单据修订、授权与回执。空间和店铺贯穿外键。Demo 的 SQLite 与 Full 的 PostgreSQL 各自单写，DuckDB 只负责分析。Full 的连接配置与旧 settings.db 解耦。
- **容量与权限**。仅向模型提供最小观察，校验读取服务端完整证据。共享预算按尝试预留与结算，失败也记账，未知保留空值，审批等待单列。个人 Key 不进入持久任务。按字段白名单记录来源、耗时、模型和版本，禁止保存私有推理。外部导出按目的地和事件 ID 去重。
- **知识与实验**。检索先过滤空间、店铺、权限和有效版本，引用需能回到段落。确认记录保留确认人及替代关系。失效来源阻止继续引用。评测固定数据、模型、工具与预算，按场景族分集。模型评审不可覆盖数量、金额或授权失败。RSI 生成端仅见开发集反馈。报告绑定基线、内容、环境与数据集摘要。发布时同事务比较并更新单店指针，回滚追加记录。
- **验证与回滚**。复用 `tests/test_tool_agent.py` 的观察后再调用、`tests/test_workbench.py` 的渠道核对、`tests/test_plans.py` 的并发与版本用例。新增契约、故障注入、跨设备和隔离库迁移演练。逐版发布与回退见[计划](plan.md)。正式费用口径未定前关闭正式自动送审。SDK、保留期、模板与角色待决项见[需求 Q1–Q4](requirements.md)。

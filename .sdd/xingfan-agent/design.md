# 星帆运营 Agent 技术方案

[平台设计](../../docs/plans/2026-12-16-xingfan-platform-design.md) · [需求](requirements.md) · [技术方案](design.md) · [实施计划](plan.md) · [任务清单](tasks.md) · [历史 PRD 与 V01–V35](../../docs/plans/2026-12-15-xingfan-agent-design.md)

2026-12-16 · 执行基线见 §6–8。§1–5 保留 09b3b8e 对应的历史证据和原始决策，已交付行为以 v1.2 为准。新增组件均为规划。

## 1. 历史应用边界与代码证据（v1.0 开发前）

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

沿用模块表的拟建目录。依赖方向为 Web → FastAPI 或 Worker → 应用服务 → 业务规则、工具端口与存储。Pi 返回提议，Harness 在本地执行后回传观察。Pi 无业务库凭据和直接审批能力。回调按 run_id、call_id 及短期授权关联，超时与取消后拒绝迟到提议。实施后采用私有管道，见 E16。避免 Worker 等待浏览器连接或令 Pi 自行重入任务 API。

| 变更与顺序 | 相似实现及复用 | 差异和兼容边界 |
| --- | --- | --- |
| v1.0 即时问数及 Pi 适配 | E03 的 stream_workbench_chat、E04 的 validate 和 E02 的 applyEvent | 保留 POST /api/chat/stream 的 mode、context、force_demo 和 complete。引擎选择另设白名单，不能把 pi 作为未识别 mode 传给原 else。Pi 输出只含产品事件 |
| v1.1 任务、模型、技能与事件 | E02 的 streamWorkbenchSSE、E07 的 User.check、E09 的 list_skills | 新 POST /api/tasks 返回 202，详情带 last_seq。GET /api/tasks/{id}/events 单独解析 id。模型绑定和技能变更需管理权限与版本，持久任务拒绝个人密钥和自报角色 |
| v1.2 批次、授权、补货和恢复 | E08 的 change、E07 的 current_user、E04 的 execute_tool | 新 /api/supply-batches 预览与启用、/api/tasks/{id}/grants 确认与撤销。保留 /api/plans/{store} 人工版本约束。MCP 无同类已接通实现，先验证发现、Schema 和故障契约 |
| v1.3 与 v1.6 知识、实验、候选 | E07 的 User.check、E08 的 change、E10 的 run_eval_suite | 按协议草案新增 search、review、experiments、rollback 等操作，分别校验读、确认、运行、发布权限。旧 /api/eval/run 维持规则模式 |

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

## 6. v1.2 复核与扩展边界

下表以 `f835f68` 为准。§1–5 为原设计记录，冲突时以本节及新增决策为准。仓库根目录执行检查。未提交的 README、试算、审批、SQL 和页面改动不进入交付基线。

| 证据 | 相对路径与符号 | 当前行为和复用边界 | 置信度 |
| --- | --- | --- | --- |
| E13 | `server.py` 的 include_router、`src/app/api/routers/tasks.py` 的 create_task、events、preview | /api 已挂载任务和供货。创建 202，按序号订阅，预览独立。复用任务关联，消息浏览另设权限 | 高，路由可见 |
| E14 | `src/app/services/full.py` 的 MIGRATIONS、migrate、authorize 与 `task_store.py` 的 command | Full 依次加载基础、供货和单据 DDL。旧程序拒绝更新的 revisions。命令按主体与动作加锁，同键异文 409 | 高，事务及版本检查明确 |
| E15 | `src/app/worker.py` 的 publish、once、serve 与 `src/app/services/planning/receipts.py` 的 deliver | outbox 主键含任务版本，Redis 唤醒，数据库领取。审批恢复已走回执。不能把 sent 当作 RabbitMQ 确认 | 高，读写分支可见 |
| E16 | `src/app/services/runtime/supervisor.py` 的 execute、`runtime/pi.py` 的 proposals、`skill_catalog.py` 的 pin、allow（后两者相对 services） | 按 topics 和检查点复用证据，最多三线程。Pi 通过受限环境的 Node 管道交换 JSON 行。当前委派校验固定清单，动态计划要单独验权 | 高，源码可见 |
| E17 | `src/app/api/routers/supply.py` 的 preview、activate 与 `src/app/services/tools/erp.py` 的 verify、read | 采购预览限 2 MB 并校验行，启用需 previous。ERP 使用 stdio MCP。复用版本冲突和工具发现，CRM 不沿用采购列 | 高，路由与客户端可见 |
| E18 | `src/app/services/ecommerce_seed.py` 的 orders、buyer_tier、init_ecommerce_sandbox | 订单按单号、店铺、渠道及等级分析，现有 30 天数据没有稳定客户标识，无法直接计算 60 天沉睡 | 高，表定义与生成逻辑 |
| E19 | `frontend/src/app/page.tsx` 的 view、TaskCenter 与 `frontend/src/features/tasks/client.ts` 的 after | 初始 ask，按店铺展示任务，按序号续读。可共用详情和导航，公开预览不能继承维护权限 | 高，前端调用可见 |
| E20 | `docker-compose.yml` 的 services、`.github/workflows/ci.yaml`、`frontend/package.json`、`pi-runtime/package.json` | Compose 为前后端，CI 有 PostgreSQL 16、Redis 7、Pi 替身测试和前端类型构建。已有 Playwright，pgvector 需另验 | 高，配置可见 |
| E21 | `requirements.txt`、`pyproject.toml`、前端依赖和 src、tests、frontend/src、pi-runtime/src | 未发现 RabbitMQ、MinIO、APScheduler、OpenTelemetry、pgvector、React Flow 或高级搜索的完整接入。先用隔离样例确认依赖组合 | 中，仅限仓库扫描 |

## 7. 新增决策与验收映射

DES-009 继续负责受限 RAG 与记忆确认，DES-010/011 的完整实验及 DES-012 交付验收移至 v1.6。表中 V 回指[需求](requirements.md)正反例。NFR-004 适用于每次交付。

| 决策 | 需求与约束 | 代码证据 | 实施选择 | 验收 |
| --- | --- | --- | --- | --- |
| DES-013 | REQ-016、NFR-003、NFR-005 | E14、E15 | 分离业务事件与既有任务唤醒。以重复投递换取可恢复，消费者账本保证业务唯一。 | V36 |
| DES-014 | REQ-017、NFR-001、NFR-005、NFR-007 | E14、E17 | 文件先写私有对象，再启用版本。Redis 加速已授权读取，定时器只发命令。 | V37 |
| DES-015 | REQ-018、NFR-001、NFR-007 | E13、E15 | 传播 Trace 上下文，先记录本地证据。采集失败不进入业务重试。 | V38 |
| DES-016 | REQ-019、NFR-006、NFR-008 | E18 | 生成器与应用命令分离，固定种子、时钟和代次，支持重置与迟到消息隔离。 | V39 |
| DES-017 | REQ-020、NFR-003、NFR-005、NFR-006 | E14、E18 | 引入店铺内的稳定客户 ID 和可冲正的会员流水，保留旧订单的汇总口径。 | V40 |
| DES-018 | REQ-021、NFR-001、NFR-006 | E18、E19 | 按快照投影档案、标签、分群和跟进，保留解释与重算版本。 | V41 |
| DES-019 | REQ-022、NFR-001、NFR-006 | E17、E18 | 复用预览与启用模式，外部连接器只定义契约。 | V42 |
| DES-020 | REQ-023、NFR-001、NFR-002 | E16、E17 | 注册角色能力、绑定模型与工具版本，标准消息保留 A2A 适配口。 | V43 |
| DES-021 | REQ-024、NFR-002、NFR-003 | E15、E16 | 复用检查点和父任务预算，版本化计划与 Blackboard 支持局部重算。 | V44 |
| DES-022 | REQ-025、NFR-001、NFR-006 | E19 | 共享筛选上下文，后台重新圈选可见客户。AI 仅产生建议。 | V45 |
| DES-023 | REQ-026、NFR-004、NFR-008 | E20、E21 | Compose Profiles 复用同一制品，Benchmark 独立冻结，公开站隔离。 | V46 |
| DES-024 | REQ-027、NFR-002、NFR-003、NFR-005 | E15、E16 | 受限 DSL 编译为统一 DAG。实例版本固定，审批后验证快照再恢复。 | V47 |
| DES-025 | REQ-028、NFR-002、NFR-005 | E13、E15 | 统一主动任务收件箱，来源保留、去重和冷却先于模型调用。 | V48 |
| DES-026 | REQ-029、REQ-030、REQ-031、NFR-001、NFR-003、NFR-005、NFR-006 | E14、E17、E18 | 活动审批绑定不可变快照，按收件人记账和执行，分开记录归因与模拟收益。 | V49、V50、V51 |
| DES-027 | REQ-032、NFR-001、NFR-006 | E19 | 视角是导航，能力由服务端逐项校验。脱敏回放与真实运行不同源。 | V52 |
| DES-028 | REQ-033、NFR-004、NFR-008 | E19、E20 | React Flow 只编辑规范化 DSL，布局元数据独立于执行语义。 | V53 |
| DES-029 | REQ-034、NFR-003、NFR-005 | E14、E18 | 退款冲正与关怀任务各按退款 ID 去重，模拟补偿走独立审批。 | V54 |
| DES-030 | REQ-035、NFR-001、NFR-006、NFR-008 | E17、E19 | Playground、Inspector 和实验室共享隔离运行入口，拓扑只展示逻辑服务。 | V55 |
| DES-031 | REQ-036、NFR-001、NFR-002、NFR-005 | E16、E19 | AI 仅生成草稿和修订，复用编译器、沙箱与人工发布。 | V56 |
| DES-032 | REQ-037、NFR-001、NFR-007 | E14、E20 | 搜索采用可重建的只读投影，高级观测通过适配器接入。 | V57 |
| DES-033 | REQ-038、NFR-001、NFR-002 | E15、E16 | 用书面演练评估目标、委托与停机条件，保留接入边界。 | V58 |

## 8. 模块、契约与恢复

下列目录、路由、配置和字段为拟建契约，由 TASK-030 记录实际归属和兼容性。保留原 FastAPI 与 Pydantic 接口、PostgreSQL 迁移方式和 Pi 私有管道。增量抽取 `src/app/modules` 下的知识、CRM、营销、审批与分析服务，`infrastructure` 实现数据库、消息、缓存、存储和观测适配器。现有 services 保留兼容入口。领域对象无 Web 或队列依赖。API、Worker、调度和模拟进程调用同一应用命令，禁止互相直接改表。

| 拟建接口（相对 /api） | 复用 | 请求、返回及边界 |
| --- | --- | --- |
| POST /knowledge/{store}/preview、/activate、/search、/review | E17 文件预览与版本激活，E14 命令回执 | 文件返回摘要与错误，启用绑定 previous。检索返回版本、段落和引用。确认或驳回需独立权限，撤权后引用不可读 |
| POST /simulations/{id}/events、/reset，/crm/{store}/imports、/segments | E13 任务与预览，E17 批次 | 只接受登记的事件名和夹具。返回 202 与任务 ID。分群返回过滤表达式、版本、总数、分页样本和排除计数。导入须分预览、启用两步 |
| POST /campaigns/{id}/submit、/decide，/workflows/{id}/validate、/publish、/runs | E13 purchase_command、E14 command | 写操作携带幂等键、期望版本和摘要，服务端重算。审批不接受客户端自报角色。校验仅返回诊断，试跑令牌无写能力 |
| GET /registry、/traces/{id}、/events，POST /lab/runs | E13 events、E17 verify、E19 续读 | 分页和游标可重取，独立校验店铺、对象及开发者能力。仅返回登记工具和脱敏内容，公开回放用静态样例 |

新增输入拒绝未知字段。空间、操作者、授权和实验代次由服务端核实。旧 /api/chat/stream、/api/tasks、/api/supply、/api/plans 保持原合同。任务 SSE 序号与业务事件 ID 分离。幂等回执重取前再次鉴权。实时订阅不触发消息重发。

### 8.1 从制度上传到定时复查

1. Full 校验 MIME、大小、解压上限和允许格式。私有 MinIO 对象按空间、店铺、来源、版本和摘要分区。先上传暂存并核摘要，再用数据库保存引用。失败不切换，孤立对象延迟核对后清理。下载代理逐次授权，禁止客户明细进入公开链接。
2. 文档状态为 uploaded → indexing → ready → active → superseded / expired。提交元数据和待处理事件后才允许异步解析。按标题与段落保留页码、文件摘要、切片和嵌入模型版本。新索引就绪前旧有效版本可查，旧版已失效则返回缺项。
3. 对每一路候选先限制空间、店铺、权限、有效期与版本，再分别做全文和 pgvector 排序，以倒数排名融合去重。引用返回前再验权。中文分词、维度和小样本召回由隔离夹具决定。向量服务不可用时标记仅全文，禁用检索仍可查库存。资料只作证据，不能指挥工具。
4. 工作摘要随任务失效。历史仅存证据引用。候选记忆经编辑、确认、驳回、替换和到期管理，记录来源人和确认人。撤回立即影响引用，定时器只补扫。业务事实以当前工具为准，冲突必须复核。
5. Redis 采用旁路缓存，键含空间、店铺、代次、权限范围、版本和查询摘要。提交后失效并设 TTL，权限与版本每次查权威库。活动排行可用有序集合，活跃估算只用于统计。Lua 滑窗限流，短锁只减争用。缓存断开允许回源，触达频控无法证明时暂停。
6. APScheduler 按店铺时区计算窗口，存 UTC 起点。数据库唯一键为范围、作业版本、窗口起点。重复调度合并，停机补扫未结窗口并标记过期，补扫不自动补发营销。执行权与租约在 Worker，定时器不直接调用模型。

### 8.2 事件可靠性

新增 domain_outbox、consumer_inbox 和死信处置记录，独立于 E15。信封含 event_id、type、schema_version、space、store_id、source、generation、aggregate_id、aggregate_version、occurred_at、correlation_id、causation_id、traceparent、payload_ref。消息只传必要引用，消费前重新核对来源和状态。首批主题为 knowledge.index.requested、order.paid、order.refunded、inventory.changed、campaign.approved。

1. 领域写入与事件同事务。投递器短租约领取，提交后投向 RabbitMQ 持久 Topic 交换机及各订阅者独立持久队列。启用持久消息、不可路由返回和 publisher confirm。无路由、超时或否定确认保留待投递。确认成功才标记发送。
2. 消费者按范围、订阅者、事件 ID 去重。同一事务写收件记录、业务结果和下游事件，提交后手动 ACK。业务唯一键同时挡住不同 ID 的重复支付、退款或发券。跨版本缺口暂存并补读，旧版只核对。禁止用缓存命中代替账本。
3. 暂时失败递增退避并限制次数，重试已可靠入队后才确认原消息。超限、非法 Schema 进入死信。重放需权限、原因和原 ID。结果未知先查回执，无法判断转人工。跟踪积压、最老事件年龄、重复、死信与重试次数。
4. OTel 从 API 经投递、消费者、任务、Run 到工具传播关联。异步恢复通过 span link 连接原轨迹。仅保留逻辑服务、状态、耗时、用量与脱敏引用。采集端中断时限量缓冲和计丢弃，本地审计独立。禁止把客户 ID 作为指标维度。

### 8.3 CRM 与营销口径

- 客户键为范围、渠道与稳定外部 ID 的映射，等级不能充当身份。现有 seed 缺 ID 的样本仅作聚合。客户、订单、行项、退货、积分流水、跟进各自有版本。完整退款冲回原积分，部分退款按累计应退差额冲正，禁止超退。退款先到进入待核对。
- 模拟器走受限命令，付款、退款、库存同步分别产生事件。读模型按已提交水位生成 DuckDB 快照。每次运行固定时钟、随机种子、场景、规则与数据版本。重置时先停旧调度，原子切新代，旧任务、消息、缓存与对象不能提交。保留审计，不清共享库。
- R 取截至业务日最近一次仍有净额的支付间隔，F 数窗口内去重有效订单，M 汇总其净支付分。无订单单列。积压示例为可售大于零且近 30 日无销量，或有货且按近 30 日日均销量计算覆盖超过 90 天。缺日、缺成本和来源不一致单列。阈值是演示夹具。
- 自然语言只生成白名单筛选树。冻结可触达客户 ID 集、数据水位、策略、制度、文案、价格、库存和预算版本。数据库以分记录最坏优惠与渠道费用，折后收入为正才用交叉乘法比较毛利率。多活动竞争按店铺、活动、SKU 稳定顺序锁定余额和可用数量。仅模拟账本预留。
- 草稿 → 待审 → 已批准 → 模拟执行 → 复盘。退回或改价需新版本。发送前再验同意、频控、资格和余额，剔除退订者并记录差异，禁止替补扩量。按活动修订、客户和动作唯一发券。失败释放未用预留，未知回执冻结。渠道只返回模拟送达、响应和关联订单。
- 示例观察窗为送达后七日，同店同客户同订单仅计最后一次合格模拟触达。转化率为有效复购人数除以去重送达人数，退款修订分子。ROI 示例为归因毛利扣除额外营销成本后除以营销投入，券折让已计入净价，不重复扣。零分母标记不可计算。规则版本与样本数同屏，禁止推断因果收益。

### 8.4 编排、视角与扩展

- 计划携带 plan_version、父子 Run、节点 ID、依赖、输入输出 Schema、角色与技能版本、剩余预算及证据引用。Registry 与工具权限取交集。Blackboard 以任务、节点、输入摘要和版本比较写入，仅存可见证据。验证失败只使依赖分支失效。Reviewer 无审批权。
- YAML 安全解析到 JSON AST，限制体积、深度与节点数。拓扑排序检查环，禁止任意代码、地址和 SQL。条件未命中标 skipped，汇合显式区分 all/any 和失败。有限循环与重规划在外层按次数、时间与共享费用停止。节点按输入版本和动作键恢复。编辑发布用乐观锁。回滚只改新实例指针。
- 开发者工具共用服务端能力清单，前端只订阅状态。ES 从事件重建客户、商品和跟进投影，按版本拒绝迟到更新。返回前查权威库，索引落后提示水位并可回源。新索引验证后切别名。指标、日志、Langfuse 适配器分别可关。
- 拟增 profile、消息与对象存储端点、调度时区、OTel 接收端和功能开关，服务端读取密钥。Demo 不加载 Full 连接。测试使用独立命名空间，启动时核查扩展、队列绑定、桶权限和迁移版本。具体变量由 TASK-030 固定。逐版测试、迁移和回退见[实施计划](plan.md)。

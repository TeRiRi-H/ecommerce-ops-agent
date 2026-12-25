# 星帆运营 Agent 开发任务

[平台设计](../../docs/plans/2026-12-16-xingfan-platform-design.md) · [需求](requirements.md) · [技术方案](design.md) · [实施计划](plan.md) · [任务清单](tasks.md) · [历史 PRD 与 V01–V35](../../docs/plans/2026-12-15-xingfan-agent-design.md)

2026-12-25 · [v1.0](../../docs/v1.0.md)、[v1.1](../../docs/v1.1.md)、[v1.2](../../docs/v1.2.md)、[v1.3](../../docs/v1.3.md)、[v1.6](../../docs/v1.6.md)、[v1.4](../../docs/v1.4.md)、[v1.5](../../docs/v1.5.md)、[v1.7](../../docs/v1.7.md)、[v1.8](../../docs/v1.8.md)、[v2.0](../../docs/v2.0.md)、[v2.1](../../docs/v2.1.md)、[v2.2](../../docs/v2.2.md)、[v2.3](../../docs/v2.3.md) 及 [v3.0 候选评审](../../docs/plans/2026-12-25-v3-mission-a2a-review.md) 完成 **64 / 64** 项。待办 **0** 项（Full PG/中间件/实模与录屏验证按各版文档分级标注）。

| 版本 | 业务验收 | 执行路径（同组可并行，具体以前置为准） |
| --- | --- | --- |
| v1.3 | 两店制度检索与确认 | 030 → 031、032 → 033、034、018 → 019 → 035 |
| v1.6 | 失败定位、改进、发布与复现 | 020–023 → 024–025 → 026–029 |
| v1.4 | 模拟交易与客户档案 | 036 → 037、038 → 039 → 040 |
| v1.5 | 选中客群生成多角色草稿 | 041 → 042、043 → 044 |
| v1.7 | 声明式流程审批恢复 | 045 → 046 → 047 |
| v1.8 | A、B 与三视角 | 048、049、052 → 050、051 → 053 |
| 第二阶段 | 画布、C、D 与 Advanced | 054–055 → 056–058 → 059–060 → 061–063 |
| v3.0 候选 | 只评审 | 064 |

## 使用约定

- 已勾选为已交付，待办不代表验收通过。路径以仓库为根，服务简称位于 `src/app/services/`，路由位于 `src/app/api/routers/`，前端组件位于 `frontend/src/components/`。具体拟建位置见[模块表](../../docs/plans/xingfan/02-modules.md)和原路线图各任务的文件段。v1.3 起按技术方案 §8 的模块边界和 TASK-030 契约清单核定新增路径。每项验收描述为人工复现步骤和预期结果，适用时同步加入自动化回归。
- 标为并行的工作仍需满足各自前置条件。每项先准备可区分成功与失败的案例，新增 Python 测试文件用 `python -m pytest -q 文件路径` 运行。浏览器用例在 frontend 安装运行器后执行 `npx playwright test tests/workbench.spec.ts` 或 `npx playwright test tests/delivery.spec.ts`。人工检查记录输入、实际结果和脱敏证据。
- 每项完成条件包括本项验证、更新说明、限定路径提交和推送 GitHub。每版按[共同检查](plan.md)补齐累计验收、迁移及回退记录。每版末项须按计划完成该版及前序回归、版本文档、部署和回退检查。当前文档变更只更新规划。

## v1.0 · 工作台与只读 Pi 调查

### TASK-001 · 确认复用范围和运行时契约

- [x] 对照 git status、git diff、HEAD 的 E01–E12 与模块表，产出按路径的复用、隔离、新建清单。标出本机试算、SQL 中断和早期草稿归属。确认 Pi SDK 与 Node 锁定方式、内部通信、Full 配置及新增测试目录。
- 追踪至 REQ-002、REQ-003、NFR-004 → DES-002、DES-003 → PLAN-001，对应原任务 01–03。
- 无前置任务。先完成清单，再启动三个并行分支。
- 验收时，逐项用 git ls-files 和 git diff -- 路径核查。清单区分基线、本地差异和建议路径，记录不兼容项与责任人，未经评审的代码不成为依赖。

### TASK-002 · 建立同店 SKU 证据和独立参考答案

- [x] 在 agent_runner.py 的热销模板增加 ID 和稳定排序。使用 diagnosis.py 的日期与核账规则，在建议的 planning/coverage.py 核对候选覆盖。agent_eval.py 的 check 独立计算对照值。
- 追踪至 REQ-002 → DES-002 → PLAN-001，对应原任务 01。
- 前置为 TASK-001。可与 TASK-003、TASK-004 并行。
- 新增 tests/test_coverage.py，构造同名同类同库存、榜尾并列、第 101 款预警、完整空集和缺 ID。分别注入缺日、GMV 上升和差额不平。只匹配目标 ID，缺证据不报空集，上涨不误归因。

### TASK-003 · 接通只读 Pi 循环与工具网关

- [x] 基于 workbench.py 的 stream_workbench_chat、tool_agent.py 的 validate 和 execute_tool，接入建议的 pi-runtime/src/loop.ts 及 runtime/pi.py、harness/gateway.py。返回实际引擎、停止原因、工具摘要和可撤销的运行标识。
- 追踪至 REQ-003、NFR-001、NFR-002、NFR-004 → DES-003 → PLAN-001，对应原任务 02。
- 前置为 TASK-001。可与 TASK-002、TASK-004 并行。
- 新增 tests/test_pi_loop.py，真实 SDK 配受控模型先查销售再依据观察查库存。第四个工具、撤销后调用和跨店提议均无执行记录。停 Pi 后原规则可用，选中 Pi 的失败单独显示。

### TASK-004 · 建立浏览器回归环境与看板返回状态

- [x] 先读 frontend/AGENTS.md 指定的 Next.js 指南。在 frontend/package.json 补测试运行器及隔离配置。修改 page.tsx、Operations.tsx、ChatWindow.tsx，保留原经营入口和店铺内筛选。
- 追踪至 REQ-001、NFR-001、NFR-004 → DES-001 → PLAN-001，对应原任务 03。
- 前置为 TASK-001。可与 TASK-002、TASK-003 并行。
- 新增 frontend/tests/workbench.spec.ts。模拟调查响应，从首页打开看板、切渠道、发起调查、再返回，核对原条件和位置。切店不再显示旧结果，公开访客无写入口。

### TASK-005 · 联调调查结论、证据与停止条件

- [x] 连接 tool_agent.py 的 run_tools、前端 sse.ts 和工作台摘要。核验完整服务端结果，输出已命中、已核实空集或证据不足。保留旧 complete 合同。
- 追踪至 REQ-001、REQ-002、REQ-003、NFR-001、NFR-002、NFR-004 → DES-001、DES-002、DES-003 → PLAN-001，对应原任务 01–03。
- 前置为 TASK-002、TASK-003、TASK-004。按前置顺序执行。
- 运行 python -m pytest -q tests/test_tool_agent.py tests/test_workbench.py，另以无 Key 和受控 Pi 各查抖音七日热销与库存。遗漏第二工具、库存超时均显示部分完成，返回不重跑，V01、V04、V05、V09、V16 通过。

## v1.1 · 多 Agent、技能与任务中心

### TASK-006 · 建立 Full 身份与持久任务底座

- [x] 从 server.py、lifespan.py、accounts.py 拆分 Full 连接和角色能力。新增任务、Run、事件、检查点、预算与 outbox 迁移和任务读写存储，保持 Demo SQLite 独立。
- 追踪至 REQ-005、NFR-001、NFR-003 → DES-005 → PLAN-002，对应原任务 05。
- 前置为 TASK-005。可与 TASK-007 并行。
- 验收时，对空库、重复初始化和失败迁移逐一检查。用两店和四角色请求他店详情与技术配置，拒绝越权，旧 /api 不变，不因配置 Full 而意外启用旧图服务。

### TASK-007 · 固定声明式 Skills 与版本

- [x] 沿用 skills_registry.py 的 OpsSkill 和既有 ID，按 PRD §7.1 建立四角色目录、SKILL.md、依赖和版本摘要，区分可编辑文字与受信工具清单。
- 追踪至 REQ-004 → DES-004 → PLAN-002，对应原任务 04。
- 前置为 TASK-005。可与 TASK-006 并行。
- 验收时，记录一次加载日志，启动只读目录，命中才加载正文和所需引用。更换正文后旧任务版本不变，禁用工具立即不可执行。

### TASK-008 · 实现受限任务命令、领取和事件续读

- [x] 在拟建 api/routers/tasks.py、worker.py 和 frontend/src/features/tasks 下提供任务列表、详情、输入、取消、重试和事件订阅。按版本写入，按租约领取，队列可重建。
- 追踪至 REQ-005、NFR-001、NFR-003 → DES-005 → PLAN-002，对应原任务 05。
- 前置为 TASK-006。可与 TASK-009 并行。
- 新增 tests/test_task_stream.py，重复订阅 after=16 均从 17 起，测试 410 补读、403 停止、取消后迟到结果和 Redis 清空。无重复运行，重建队列后未完成任务可继续。

### TASK-009 · 验证共享额度与角色模型切换

- [x] 以 tool_agent.py 为基线接入 runtime/models.py、runtime/supervisor.py 和角色配置界面。校验模型能力、店铺与硬额度，展示尝试和失败原因。
- 追踪至 REQ-004、REQ-006、NFR-002 → DES-004 → PLAN-002，对应原任务 04–05。
- 前置为 TASK-006、TASK-007。可与 TASK-008 并行。
- 新增 tests/test_supervisor.py。四角色共享默认绑定，新增库存覆盖只影响新任务。模拟限流、无备选、能力不足、凭据撤销和最后一份并发配额。仅合格备选接管，失败尝试计账。

### TASK-010 · 交付父子任务视图与角色隔离

- [x] 在任务详情聚合父子 Run、任务预算和模型切换记录。仅 Supervisor 可委派，专业 Agent 限只读和一层深度。服务端与导航均按能力裁剪。
- 追踪至 REQ-004、REQ-005、REQ-006、NFR-001、NFR-002、NFR-003 → DES-004、DES-005 → PLAN-002，对应原任务 04–05。
- 前置为 TASK-008、TASK-009。按前置顺序执行。
- 验收时，比较简单问数与复合调查轨迹。简单无子 Run，复杂至多三个，子角色请求写入被拒。分别用运营、主管、维护者、管理员打开同一详情和配置链接，切店清空旧订阅。

## v1.2 · ERP、补货委托与审批恢复

### TASK-011 · 交付自研只读 ERP 沙箱和 MCP Client

- [x] 在拟建 erp-mcp/server.py 与 services/tools/erp.py 建立发现、Schema 核验、健康检查和只读供货查询。用固定店铺和版本装载合成供应商、条款、在途与到货记录。
- 追踪至 REQ-007、NFR-001 → DES-006 → PLAN-003，对应原任务 06。
- 前置为 TASK-010。可与 TASK-013 并行。
- 新增 tests/test_erp_integration.py，用真实客户端查部分收货与取消。禁用未登记工具和变更 Schema，断开服务应明确缺失字段、时间与受影响商品。

### TASK-012 · 实现 Excel 和 CSV 批次预览与启用

- [x] 在拟建 api/routers/supply.py、erp-mcp/sources.py 与导入预览页实现模板、列映射、行错误、摘要确认与活动批次切换。采购行用单号和行号查重。
- 追踪至 REQ-007、NFR-001 → DES-006 → PLAN-003，对应原任务 06。
- 前置为 TASK-011。可与 TASK-013 并行。
- 验收时，同一批次用两种格式验证，重复上传不叠加。未知 SKU、跨店、过期和已收加取消超订购均不得替换有效批次。断开 MCP 不读取沙箱，旧任务仍指向原批次。

### TASK-013 · 验证人工单据在 Full 的等价性

- [x] 基于 plans.py 的 change、accounts.py 的 plan_events 抽出共用业务服务。按计划演练修订、明细、授权、回执和待投递记录迁移，区分整表快照与任务命中子集。
- 追踪至 REQ-009、REQ-010、NFR-003、NFR-004 → DES-007、DES-008 → PLAN-003，对应原任务 07–08。
- 前置为 TASK-010。可与 TASK-011、TASK-012 并行。
- 运行 python -m pytest -q tests/test_plans.py，并对隔离库执行相同状态序列。比较每版商品量、创建人、审批人、未结单和冲突。两人同版仅一人成功，人工草稿不被覆盖。

### TASK-014 · 把有效在途和箱规接入补货复核

- [x] 复核 E12 后在 planning/quote.py 建立唯一试算规则，Restock.tsx 分列建议与人工数量、有效在途来源、报价和到货前风险。旧版缺来源标未知。
- 追踪至 REQ-008 → DES-007 → PLAN-003，对应原任务 07。
- 前置为 TASK-012、TASK-013。按前置顺序执行。
- 验收时，按需求样例手算 P103 得 53 件净需、60 件建议、5 箱、约 1.3 天可售。再查部分收货、期外、逾期、未知、确认零、净需零和零销量，不重复扣减或强行起订。

### TASK-015 · 落实三种执行模式与累计额度

- [x] 在任务授权接口、harness/grants.py 与复核页提供显式授权、撤销、改量失效和人工送审。绑定快照与最终清单，按件和分核验。正式口径未定时锁住正式代办。
- 追踪至 REQ-009、NFR-001、NFR-003 → DES-007 → PLAN-003，对应原任务 07。
- 前置为 TASK-014。按前置顺序执行。
- 新增 tests/test_delegation.py。三模式输入同一送审指令。验证 5000 分、5001 分、55 件、重复 SKU、无报价、过期、撤销及人工改量。仅显式授权且未超限者可继续，主管审批不可代理。

### TASK-016 · 保证写入、回执、扣额和投递一致

- [x] 在单据服务、planning/receipts.py、tasks/recovery.py 与 Worker 中建立动作唯一键、检查点和租约校验。同事务提交单据、回执、额度与 outbox。
- 追踪至 REQ-010、NFR-002、NFR-003、NFR-004 → DES-008 → PLAN-003，对应原任务 08。
- 前置为 TASK-015。按前置顺序执行。
- 新增 tests/test_resume.py。注入提交前失败、提交后丢回应、重复事件、双 Worker、模型切换与未知回执。回滚时无扣额，成功后恰一次，未知先核对。恢复不使用个人 Key。

### TASK-017 · 跨设备走通审批和重启复盘

- [x] 在 Restock.tsx 与任务审批详情连接授权、版本差异、待办人和证据。用真实 Pi SDK、受控模型、真实 MCP 沙箱完成集成，明确标记替身。
- 追踪至 REQ-007、REQ-009、REQ-010、NFR-001、NFR-002、NFR-003 → DES-006、DES-007、DES-008 → PLAN-003，对应原任务 08。
- 前置为 TASK-016。按前置顺序执行。
- 验收时，手机补充在途，桌面核对同单。重启 Worker，退回、改量、人工重提、批准后复盘。改变库存再恢复应要求复核，原审批保持可查，未发生采购，核对 PLAN-003 全部场景。

## v1.3 · 中间件与制度检索

### TASK-030 · 冻结运行契约与迁移演练

- [x] 对照 full.py、worker.py、docker-compose.yml 和 CI，交付 docs/v1.3.md 的进程、拟建模块、配置、端口、依赖锁、主题、桶、权限和测试路径表。用隔离副本验证 pgvector、Redis、RabbitMQ、MinIO、调度与 OTel 测试接收端。
- 追踪至 REQ-016、REQ-017、REQ-018、NFR-001、NFR-003、NFR-005、NFR-007 → DES-013、DES-014、DES-015 → PLAN-004。
- 前置为 TASK-017。按前置顺序执行。
- 验收时，在空库和 v1.2 副本各启动两次，记录扩展与健康状态。用旧程序读取新 revisions 应拒绝，兼容制品可读，Demo 断开所有新增依赖仍能问数。

### TASK-031 · 分离领域事件与任务唤醒

- [x] 以 full.MIGRATIONS 追加领域投递、收件和死信表，建立 Topic 投递器、索引与通知订阅者、授权重放入口。保持 worker.publish 原行为。
- 追踪至 REQ-016、NFR-003、NFR-005 → DES-013 → PLAN-004。
- 前置为 TASK-030。可与 TASK-032 并行。
- 验收时，注入无路由、确认丢失、消费者提交后退出、乱序及非法版本。恢复后相同事实各订阅者只生效一次，死信可查可重放。跑 tests/test_task_stream.py 与 tests/test_resume.py。

### TASK-032 · 建立私有对象与文件版本

- [x] 仿 supply.preview、activate 建立知识文件校验、私有 MinIO 和本地样例适配。持久化对象摘要、段落来源与索引状态，启用检查 previous。
- 追踪至 REQ-017、NFR-001、NFR-005、NFR-007 → DES-014 → PLAN-004。
- 前置为 TASK-030。可与 TASK-031 并行。
- 验收时，两店同名上传，校验越权下载拒绝。模拟上传中止、解析失败和重复激活，旧版保持有效，孤立对象可清点。

### TASK-033 · 调度复查并处理缓存失效

- [x] 在独立 APScheduler 进程生成制度复查窗口。Worker 执行，Redis 提供旁路缓存、限流及短租约，数据库保留唯一窗口和权限版本。
- 追踪至 REQ-016、REQ-017、NFR-001、NFR-003、NFR-005、NFR-007 → DES-013、DES-014 → PLAN-004。
- 前置为 TASK-031。可与 TASK-034、TASK-018 并行。
- 验收时，双进程跨日触发同一窗口，重启补扫只生成一次。预热后撤权与过期均不返回旧文，断 Redis 可查权威库。

### TASK-034 · 串联基础 OTel 轨迹

- [x] 从 server.py、worker.once、投递器和 Harness 传递关联 ID。提供本地脱敏摘要和受控采集端，默认关闭外部发送。
- 追踪至 REQ-018、NFR-001、NFR-007 → DES-015 → PLAN-004。
- 前置为 TASK-031。可与 TASK-033、TASK-018 并行。
- 验收时，跟踪一次请求跨消息到执行，核对 span 关联。关闭采集器重放，业务不重复，导出无原文、令牌或私有推理。

### TASK-018 · 隔离任务经验与当前业务事实

- [x] 在 task_store.py 与拟建 knowledge/search.py 中分别生成任务内工作摘要、历史任务证据索引和带版本的业务文档段落。先授权再全文和向量检索。将索引消费者接入已验证的对象与消息适配器，回显文档页码及片段。
- 追踪至 REQ-011、NFR-001 → DES-009 → PLAN-004，对应原任务 09。
- 前置为 TASK-031、TASK-032。可与 TASK-033、TASK-034 并行。
- 验收时，用同一供应商在两店的冲突制度测试。只返回本店有效版本、文件名和段落。历史退回量不能覆盖当前库存，撤权后原链接失效，未命中明确提示。

### TASK-019 · 交付记忆确认和失效流程

- [x] 在 knowledge/review.py、知识接口和审核页加入带来源的候选、编辑、确认、驳回、替换与有效期，保留处理人和修订。
- 追踪至 REQ-011、NFR-001 → DES-009 → PLAN-004，对应原任务 09。
- 前置为 TASK-018、TASK-033。按前置顺序执行。
- 新增 tests/test_knowledge.py，输入供应商箱规变更。未确认和已过期版本不可参与建议。确认后与最新采购冲突要求复核。关闭检索后确定性取数仍可用。

### TASK-035 · 交付两店制度复查演示

- [x] 将上传、索引、检索、记忆审核和定时失效接入工作台。补齐实际集成测试、CI 服务及 docs/v1.3.md 演练记录。
- 追踪至 REQ-016、REQ-017、REQ-018、NFR-001、NFR-003、NFR-005、NFR-007 → DES-013、DES-014、DES-015 → PLAN-004。
- 前置为 TASK-019、TASK-034。按前置顺序执行。
- 验收时，两店上传冲突箱规并确认其一，推进至失效，重放索引事件，核查引用、两份订阅回执与本地链路。重跑 V13、V36–V38 和 P103。

## v1.4 · 模拟交易与 CRM

### TASK-036 · 建立隔离业务模拟器

- [x] 扩展 ecommerce_seed.py 的数据契约，提供固定种子、虚拟时钟、事件注入与代次切换。覆盖注册、浏览加购、支付退款、库存、响应、销量突增与沉睡。
- 追踪至 REQ-019、NFR-006、NFR-008 → DES-016 → PLAN-008。
- 前置为 TASK-029。按前置顺序执行。
- 验收时，同种子生成两次，逐项核对摘要。复位后注入旧代订单，当前账本不变。30 天旧数据不能推断 60 天沉睡。

### TASK-037 · 实现客户身份和会员流水

- [x] 在 Full 交易服务增加客户映射、会员、支付、库存、退款和积分成长流水。订阅 order.paid 与 order.refunded，按业务单号冲正。
- 追踪至 REQ-020、NFR-003、NFR-005、NFR-006 → DES-017 → PLAN-008。
- 前置为 TASK-036。可与 TASK-038 并行。
- 验收时，支付两次、退款先到、部分退再全退，核对净额、积分和模拟库存。异店同号独立，缺身份订单仅进入汇总。

### TASK-038 · 导入客户并验证外部契约

- [x] 复用 supply 路由的版本预览模式，建立 CSV/XLSX 列映射、错误清单和来源记录。为 CRM MCP、REST、Webhook 和渠道提供离线契约样例。
- 追踪至 REQ-022、NFR-001、NFR-006 → DES-019 → PLAN-008。
- 前置为 TASK-036。可与 TASK-037 并行。
- 验收时，导入重复、缺列和错店文件，失败批次不切换，重复启用不增客。外部替身断开不混入模拟记录。

### TASK-039 · 交付 CRM 档案与分群

- [x] 在客户服务和前端业务工作台展示档案、积分、标签来源、RFM、生命周期、分群快照以及跟进责任人、提醒和结果。
- 追踪至 REQ-021、NFR-001、NFR-006 → DES-018 → PLAN-008。
- 前置为 TASK-037、TASK-038。按前置顺序执行。
- 验收时，对照 59 天、60 天、净额门槛与退款样本，手算 R/F/M 并核对名单。更新标签不能更改已冻结客群，切店后原档案不可见。

### TASK-040 · 验证交易重放与客户复盘

- [x] 在演示入口加入支付、退款、复位场景，记录快照、消费水位和客户变化差异。
- 追踪至 REQ-019、REQ-020、REQ-021、REQ-022、NFR-001、NFR-003、NFR-005、NFR-006、NFR-008 → DES-016、DES-017、DES-018、DES-019 → PLAN-008。
- 前置为 TASK-039。按前置顺序执行。
- 验收时，模拟 100 笔支付并重复投递，核对订单、档案和库存。重建后复演 V39–V42，两次业务摘要一致，公开访客不写共享库。

## v1.5 · 多 Agent 营销草案

### TASK-041 · 建立角色注册与能力发现

- [x] 在 skill_catalog、runtime/models 和 supervisor 增加八角色配置、旧角色映射、模型覆盖和版本化消息校验。保留 A2A 接口定义。
- 追踪至 REQ-023、NFR-001、NFR-002 → DES-020 → PLAN-009。
- 前置为 TASK-040。按前置顺序执行。
- 验收时，列出角色与可用工具。简单问数不委派，伪造能力与过期版本被拒绝。旧测试 tests/test_supervisor.py 和 tests/test_skill_catalog.py 通过。

### TASK-042 · 执行结构化并行计划

- [x] 扩展 supervisor.execute、task_store 和检查点，支持依赖、独立上下文、Blackboard、Reviewer、有限重规划和共享成本预留。
- 追踪至 REQ-024、NFR-002、NFR-003 → DES-021 → PLAN-009。
- 前置为 TASK-041。可与 TASK-043 并行。
- 验收时，并行调查时移除成本，再补齐并恢复。库存和客群证据未重复获取，过期分支被拒。两次争抢末个配额至多一次成功。

### TASK-043 · 从选中客户生成建议

- [x] 在 page.tsx 和客户详情传递授权筛选条件、所选 ID 与上下文。生成可编辑的摘要、分群表达式、推荐标签、纪要与文案。
- 追踪至 REQ-025、NFR-001、NFR-006 → DES-022 → PLAN-009。
- 前置为 TASK-041。可与 TASK-042 并行。
- 验收时，对选中三人切店后重放请求，拒绝越权。正常返回可查看过滤条件，取消建议后标签、跟进与活动账本不变。

### TASK-044 · 演示跨域协作草稿

- [x] 将 CRM 入口、库存证据与多角色结果接入 TaskCenter，展示分支、预算、驳回与重规划。
- 追踪至 REQ-023、REQ-024、REQ-025、NFR-001、NFR-002、NFR-003、NFR-006 → DES-020、DES-021、DES-022 → PLAN-009。
- 前置为 TASK-042、TASK-043。按前置顺序执行。
- 验收时，从客群发起库存营销分析，注入一次工具失败并恢复。验证 V43–V45，输出仅为草案，不出现发券回执。

## v1.6 · Trace、Eval、RSI 与交付复现

### TASK-020 · 串联本地 Trace 与成本证据

- [x] 在 evaluation/trace.py 与 RunTrace 视图关联 Task、父子 Run、工具、审批和恢复。按尝试记录引擎、价格版本、耗时、用量、失败类别及证据引用。
- 追踪至 REQ-012、NFR-001、NFR-002 → DES-010 → PLAN-005，对应原任务 10。
- 前置为 TASK-035。可与 TASK-022 并行。
- 验收时，并行两次调查后等待审批再恢复，核对总墙钟、主动时间和等待时间。缺价格保留未知，硬限额无法预留时下一付费调用为零，固定模型故障不切换。

### TASK-021 · 验证可选观测导出

- [x] 为 evaluation/export.py 增加默认关闭的脱敏事件导出和目的地去重。用测试接收端验证可选接口，外部平台配置保持独立。
- 追踪至 REQ-015、NFR-001 → DES-010 → PLAN-005，对应原任务 10。
- 前置为 TASK-020。可与 TASK-022、TASK-023 并行。
- 新增 tests/test_trace.py，断开后重复投递相同事件，核对本地结果、有效接收数和账本。无新增业务动作、费用、认证头或私有消息。

### TASK-022 · 冻结业务评测集与复核清单

- [x] 依据 agent_eval.py 和 PRD §8.1 在拟建 evals/xingfan/manifest.json 登记唯一 ID、场景族、数据快照、参考答案、评分规则和复核状态。现有样本复核去重后方可纳入。
- 追踪至 REQ-012、NFR-004 → DES-010 → PLAN-005，对应原任务 11。
- 前置为 TASK-035。可与 TASK-020、TASK-021 并行。
- 验收时，按 PRD 原类别顺序核对 25、15、20、15、10、10、15、15、10、15，共 150 条。重复运行不新增样本，跨集同族和缺参考答案均阻止放行。

### TASK-023 · 建立独立评分和配对报告

- [x] 扩展 scripts/evaluate_agent.py、evaluation/scoring.py、实验接口和 EvalDrawer。区分规则、替身、实模与故障注入，输出逐题报告、首次通过和最终完成分母、耗时分位与缺项。
- 追踪至 REQ-012、NFR-002、NFR-004 → DES-010 → PLAN-005，对应原任务 11。
- 前置为 TASK-020、TASK-022。可与 TASK-021 并行。
- 新增 tests/test_benchmark.py。分别注入 53 件错量、漏报到货风险和越权写入，得到不同错误。独立模型不能改写硬失败，人工处置有记录。缺题、污染和模型故障不产生完整通过报告。

### TASK-024 · 从失败证据生成可审查的候选

- [x] 以 evaluation 失败项和 skill_catalog.py 与受控 Prompt 固定版本为输入，在 improvement/candidates.py 生成单个 Prompt 或 Skill 文本差异。排除数据、工程和运行故障，限制轮数与成本。
- 追踪至 REQ-013、NFR-001、NFR-004 → DES-011 → PLAN-006，对应原任务 12。
- 前置为 TASK-021、TASK-023。按前置顺序执行。
- 验收时，对比缺到货字段、服务断线与有日期却漏查三种轨迹。只有最后一种可进入人工确认的开发集。下一轮引用上一轮反馈，无改善或预算耗尽停止，禁止修改权限或评分答案。

### TASK-025 · 执行冻结验收、单店发布和回滚

- [x] 在 improvement/releases.py、候选审核接口与 Compare 页面展示版本摘要、配对差异、拒绝原因和批准人。隔离独立验收答案，原子比较基线后切换单店指针。
- 追踪至 REQ-013、NFR-001、NFR-004 → DES-011 → PLAN-006，对应原任务 12。
- 前置为 TASK-024。按前置顺序执行。
- 新增 tests/test_releases.py。旧 16 题完整且无退化，独立题至少修复一项且无新增硬错误。缺题、改内容或基线变化均拒绝。人工批准 A 店，核对 B 店和历史不变，再回滚并检查下一轮基线。

### TASK-026 · 交付只读四场景和访客隔离

- [x] 在公开入口和 workbench.py 服务端限制写入与付费调用。四场景标识规则试算、合成回放或脱敏实测，展示数据日期和版本。
- 追踪至 REQ-014、REQ-026、NFR-008、NFR-001、NFR-004 → DES-012、DES-023 → PLAN-007，对应原任务 13。
- 前置为 TASK-025。可与 TASK-027、TASK-028 并行。
- 扩展 frontend/tests/delivery.spec.ts。无登录遍历四场景和重置，两个访客互不影响。使用模拟请求头测试付费拦截，检查服务端调用记录和数据库均无业务变更。

### TASK-027 · 从空环境验证 Full 启动和恢复

- [x] 扩展 docker-compose.yml、DEPLOY.md 和拟建 scripts/initialize_sandbox.py。按 Demo / Full 分离 Compose Profiles，预留 Advanced，隔离服务配置、数据卷与健康检查，明确无 Key 时的可用路径。
- 追踪至 REQ-014、REQ-026、NFR-008、NFR-003、NFR-004 → DES-012、DES-023 → PLAN-007，对应原任务 13。
- 前置为 TASK-025。可与 TASK-026、TASK-028 并行。
- 验收时，在干净环境依部署说明启动两次，重复装载后导入批次、用户、任务和审批历史均保留。重启 Worker，主管批准后只恢复一次。核对无企业 ERP 与外部观测仍可演示。

### TASK-028 · 独立复现基线并接入普通 CI

- [x] 在 scripts/evaluate_agent.py 和 .github/workflows/ci.yaml 增加无密钥复现、脚本重复初始化与冒烟检查。实模实验另行启用并限制费用。
- 追踪至 REQ-014、REQ-026、NFR-008、NFR-004 → DES-012、DES-023 → PLAN-007，对应原任务 13。
- 前置为 TASK-025。可与 TASK-026、TASK-027 并行。
- 验收时，在无前端、无真实 ERP 环境两次执行 python scripts/evaluate_agent.py --out tmp/rules.json，保留各次副本。逐题业务结果一致，报告可追溯。常规作业未调用付费模型。

### TASK-029 · 核验交付入口与证据

- [x] 更新中英文 README、DEPLOY.md、API 说明、架构与时序图、脱敏报告和演示视频。逐项标明产品版本、数据性质与限制。
- 追踪至 REQ-014、REQ-026、NFR-008、NFR-001、NFR-004 → DES-012、DES-023 → PLAN-007，对应原任务 13。
- 前置为 TASK-026、TASK-027、TASK-028。按前置顺序执行。
- 验收时，用同一提交从三个入口逐步复核。检查链接、视频中的一次恢复、CI 记录和报告版本，无凭据泄漏。逐版 V01 至 V35 有实际结果，未执行项不得标通过。

## v1.7 · 声明式工作流

### TASK-045 · 统一受限计划和工作流编译

- [x] 从 v1.5 计划抽取节点与类型注册表。增加安全 YAML/JSON 解析、变量检查、拓扑排序、版本与审批模板。
- 追踪至 REQ-027、NFR-002、NFR-003、NFR-005 → DES-024 → PLAN-010。
- 前置为 TASK-029。按前置顺序执行。
- 验收时，两种格式生成相同规范摘要，循环、未知节点、过深输入、越权引用和类型错误均在运行前拒绝。

### TASK-046 · 实现节点调度与审批恢复

- [x] 复用 worker.once、task_store、Harness 与回执运行条件、并行、汇合、补充输入及有上限的外层循环。记录实例版本和节点状态。
- 追踪至 REQ-027、NFR-002、NFR-003、NFR-005 → DES-024 → PLAN-010。
- 前置为 TASK-045。按前置顺序执行。
- 验收时，分支跳过时按汇合策略结束，等待审批时重启并修改模板，旧实例沿用原版。重投只一次生效，超限明确暂停。

### TASK-047 · 演示声明式日报流程

- [x] 提供含知识引用、工具、审批、文件输出的日报模板、试运行与发布入口。将标准任务路由到同一执行器。
- 追踪至 REQ-027、NFR-002、NFR-003、NFR-005 → DES-024 → PLAN-010。
- 前置为 TASK-046。按前置顺序执行。
- 验收时，以固定窗口执行 V47。沙箱不注册定时任务，批准后仅保存一份报告，回滚后新实例取上一版本。

## v1.8 · 主动运营与 A、B 验收

### TASK-048 · 建立主动任务收件箱

- [x] 接入事件、定时和手动命令，记录触发原因、优先级、窗口、冷却、预算和处理意见。按当前身份重验。
- 追踪至 REQ-028、NFR-002、NFR-005 → DES-025 → PLAN-011。
- 前置为 TASK-047。可与 TASK-049、TASK-052 并行。
- 验收时，同窗重复事件只建一次，冷却内未调用模型。运营可采纳、调整、拒绝并看到原因，旧授权无法恢复。

### TASK-049 · 实现活动审批和模拟渠道

- [x] 营销域增加活动修订、名单快照、券、库存与预算预留、频控、人工批准、模拟回执和效果账本。按分核账。
- 追踪至 REQ-029、NFR-001、NFR-003、NFR-005、NFR-006 → DES-026 → PLAN-011。
- 前置为 TASK-047。可与 TASK-048、TASK-052 并行。
- 验收时，并发批准争抢最后额度，只有合规版本可用。退订、改价与频控故障暂停对应发送。回执未知不重复发券，零分母不显示收益率。

### TASK-052 · 提供三种视角和两种工作台

- [x] 在 page.tsx、TaskCenter、CRM 和演示入口增加风险收件箱、业务卡片、指标图、步骤与脱敏 Trace。默认访客进入场景选择。
- 追踪至 REQ-032、NFR-001、NFR-006 → DES-027 → PLAN-011。
- 前置为 TASK-047。可与 TASK-048、TASK-049 并行。
- 验收时，桌面圈选、手机查看审批、开发者追踪同一任务。切店清空上下文，深链越权被拒。两个访客重置互不影响。

### TASK-050 · 打通 A 库存积压营销

- [x] 在工作台串联分群、成本、库存、营销、文案、独立审核、模拟发放和活动报告。
- 追踪至 REQ-030、NFR-001、NFR-003、NFR-005、NFR-006 → DES-026 → PLAN-011。
- 前置为 TASK-048、TASK-049。可与 TASK-051、TASK-052 并行。
- 验收时，执行设计 §3 的 20 元券、21 元券及 101 人反例。审批后重复投递，逐笔核对库存、预算和模拟回执。

### TASK-051 · 打通 B 高价值召回

- [x] 以 APScheduler 触发客户分群，检索会员制度，生成召回建议和审批，模拟响应并按观察窗归因。
- 追踪至 REQ-031、NFR-001、NFR-003、NFR-005、NFR-006 → DES-026 → PLAN-011。
- 前置为 TASK-048、TASK-049。可与 TASK-050、TASK-052 并行。
- 验收时，固定业务日检查 59/60 天与 1,000 元边界。触达前复购者被排除。重复调度无重复活动，退款修订净复购记录。

### TASK-053 · 验收首版营销闭环

- [x] 交付 A/B、补货场景卡、脱敏回放及 Full 故障演练，保留既有四个公开基线场景。
- 追踪至 REQ-028、REQ-029、REQ-030、REQ-031、REQ-032、NFR-001、NFR-002、NFR-003、NFR-005、NFR-006 → DES-025、DES-026、DES-027 → PLAN-011。
- 前置为 TASK-050、TASK-051、TASK-052。按前置顺序执行。
- 验收时，按 V48–V52 执行正常、断线、重放和重置。核对模拟标签、回执、报告与真实外发数为零。重跑 V32–V35。

## v2.0 · 可视化工作流

### TASK-054 · 提供 React Flow 画布

- [x] 工作流页面支持节点拖放、变量提示、模板、布局、导入导出与版本差异，后端复用原编译器。
- 追踪至 REQ-033、NFR-004、NFR-008 → DES-028 → PLAN-012。
- 前置为 TASK-053。按前置顺序执行。
- 验收时，导入日报模板并改变布局，导出再导入语义不变。错误端口或变量展示节点级错误，服务端拒绝。

### TASK-055 · 交付可视化试跑与回滚

- [x] 将节点状态、Token、耗时、单步调试、失败重试及版本回退接入工作流详情。
- 追踪至 REQ-033、NFR-004、NFR-008 → DES-028 → PLAN-012。
- 前置为 TASK-054。按前置顺序执行。
- 验收时，执行 V53，暂停中替换模板，恢复后旧实例保持原版，单步试跑不写业务账本。

## v2.1 · C 与开发者实验室

### TASK-056 · 打通 C 退款关怀

- [x] 退款消费者衔接客户价值、售后知识、CRM 跟进与补偿审批。缺制度时仅创建人工待办。
- 追踪至 REQ-034、NFR-003、NFR-005 → DES-029 → PLAN-013。
- 前置为 TASK-055。可与 TASK-057 并行。
- 验收时，重放同一 VIP 退款两次，只有一项关怀、一份冲正和至多一份模拟补偿。审核拒绝时不发券。

### TASK-057 · 建设受限开发者工具

- [x] 开发者视角接入 Playground、MCP Inspector、实时事件浏览器和服务拓扑，关联获授权的模型、技能、记忆、工作流、评测与改进记录。
- 追踪至 REQ-035、NFR-001、NFR-006、NFR-008 → DES-030 → PLAN-013。
- 前置为 TASK-055。可与 TASK-056 并行。
- 验收时，从事件定位节点与工具证据。任意地址、未登记工具和跨店记录不可访问，拓扑无凭据或内部地址。

### TASK-058 · 交付故障实验室与 C 回放

- [x] 隔离实验空间提供事件注入、队列积压、故障重试、死信处置、工具失败与恢复、快照复位。公开入口仅回放。
- 追踪至 REQ-034、REQ-035、NFR-001、NFR-003、NFR-005、NFR-006、NFR-008 → DES-029、DES-030 → PLAN-013。
- 前置为 TASK-056、TASK-057。按前置顺序执行。
- 验收时，两空间同时演练 V54、V55。复位其中一个，另一个状态不变。公开调用注入接口返回拒绝。

## v2.2 · D 自然语言生成工作流

### TASK-059 · 自然语言生成可编辑草稿

- [x] 在工作流中心按获授权能力生成 DSL，支持修改差异、合法性诊断、沙箱试跑和人工发布。
- 追踪至 REQ-036、NFR-001、NFR-002、NFR-005 → DES-031 → PLAN-014。
- 前置为 TASK-058。按前置顺序执行。
- 验收时，输入周一九点生成报告的指令。发布前调度表为空，越权节点拒绝。修改后必须重验，回滚不修改历史。

### TASK-060 · 打通 D 每周经营报告

- [x] 按窗口汇总销售、库存和客户流失，生成 MinIO 报告，异常时创建待办。提供发布与撤销演示。
- 追踪至 REQ-036、NFR-001、NFR-002、NFR-005 → DES-031 → PLAN-014。
- 前置为 TASK-059。按前置顺序执行。
- 验收时，执行 V56 的正常和异常窗。重复触发各一份报告，只有异常窗产生一个待办，暂停后下一窗口不再运行。

## v2.3 · Advanced 检索与观测

### TASK-061 · 交付业务搜索投影

- [x] 从领域事件维护 Elasticsearch 客户、商品和跟进索引，提供版本水位、组合过滤、中文查询与回源。
- 追踪至 REQ-037、NFR-001、NFR-007 → DES-032 → PLAN-015。
- 前置为 TASK-060。可与 TASK-062 并行。
- 验收时，旧事件迟到不覆盖新版。撤权即时生效。重建影子索引比对授权命中数，断开引擎仍能查询。

### TASK-062 · 接入高级观测

- [x] 在 Advanced Profile 增加 Prometheus、Grafana、Loki 与 Langfuse 适配，展示任务耗时、死信、模型费用和审计关联。
- 追踪至 REQ-037、NFR-001、NFR-007 → DES-032 → PLAN-015。
- 前置为 TASK-060。可与 TASK-061 并行。
- 验收时，按同一 Trace 对照本地脱敏证据。断开目的地、恢复后重投，费用与执行次数不变。

### TASK-063 · 验收 Advanced 可插拔部署

- [x] 交付 Compose 组合、容量报告、告警和降级说明。对照相同快照复核 Full 及 Advanced。
- 追踪至 REQ-037、NFR-001、NFR-007 → DES-032 → PLAN-015。
- 前置为 TASK-061、TASK-062。按前置顺序执行。
- 验收时，执行 V57，全部高级组件断开仍能完成 A/B。核对业务摘要、资源峰值和 P95，标记未测项。

## v3.0 候选 · 仅评审

### TASK-064 · 评审长期 Mission 与 A2A 边界

- [x] 在 docs/plans 交付长期目标分解、连续窗口、分母、毛利与费用、委托信任、暂停撤权和终止条件评审稿。
- 追踪至 REQ-038、NFR-001、NFR-002 → DES-033 → PLAN-016。
- 前置为 TASK-063。按前置顺序执行。
- 验收时，以季度复购率目标推演超预算、撤权和外部委托失败，逐项记录 V58 决定与未决项。无运行时改动。

## 覆盖矩阵

各列汇总同一需求涉及的决策、版本和任务。NFR 行列出专项检查，逐版公共约束仍适用于全程。逐项依赖见上文，主决策以[技术方案](design.md)为准。已覆盖仅指有任务负责。

| 需求 | 主设计决策 | 里程碑 | 任务 | 设计覆盖 |
| --- | --- | --- | --- | --- |
| REQ-001 | DES-001 | PLAN-001 | TASK-004、TASK-005 | 已覆盖 |
| REQ-002 | DES-002 | PLAN-001 | TASK-001、TASK-002、TASK-005 | 已覆盖 |
| REQ-003 | DES-003 | PLAN-001 | TASK-001、TASK-003、TASK-005 | 已覆盖 |
| REQ-004 | DES-004 | PLAN-002 | TASK-007、TASK-009、TASK-010 | 已覆盖 |
| REQ-005 | DES-005 | PLAN-002 | TASK-006、TASK-008、TASK-010 | 已覆盖 |
| REQ-006 | DES-004 | PLAN-002 | TASK-009、TASK-010 | 已覆盖 |
| REQ-007 | DES-006 | PLAN-003 | TASK-011、TASK-012、TASK-017 | 已覆盖 |
| REQ-008 | DES-007 | PLAN-003 | TASK-014 | 已覆盖 |
| REQ-009 | DES-007 | PLAN-003 | TASK-013、TASK-015、TASK-017 | 已覆盖 |
| REQ-010 | DES-008 | PLAN-003 | TASK-013、TASK-016、TASK-017 | 已覆盖 |
| REQ-011 | DES-009 | PLAN-004 | TASK-018、TASK-019 | 已覆盖 |
| REQ-012 | DES-010 | PLAN-005 | TASK-020、TASK-022、TASK-023 | 已覆盖 |
| REQ-013 | DES-011 | PLAN-006 | TASK-024、TASK-025 | 已覆盖 |
| REQ-014 | DES-012 | PLAN-007 | TASK-026、TASK-027、TASK-028、TASK-029 | 已覆盖 |
| REQ-015 | DES-010 | PLAN-005 | TASK-021 | 已覆盖 |
| REQ-016 | DES-013 | PLAN-004 | TASK-030、TASK-031、TASK-033、TASK-035 | 已覆盖 |
| REQ-017 | DES-014 | PLAN-004 | TASK-030、TASK-032、TASK-033、TASK-035 | 已覆盖 |
| REQ-018 | DES-015 | PLAN-004 | TASK-030、TASK-034、TASK-035 | 已覆盖 |
| REQ-019 | DES-016 | PLAN-008 | TASK-036、TASK-040 | 已覆盖 |
| REQ-020 | DES-017 | PLAN-008 | TASK-037、TASK-040 | 已覆盖 |
| REQ-021 | DES-018 | PLAN-008 | TASK-039、TASK-040 | 已覆盖 |
| REQ-022 | DES-019 | PLAN-008 | TASK-038、TASK-040 | 已覆盖 |
| REQ-023 | DES-020 | PLAN-009 | TASK-041、TASK-044 | 已覆盖 |
| REQ-024 | DES-021 | PLAN-009 | TASK-042、TASK-044 | 已覆盖 |
| REQ-025 | DES-022 | PLAN-009 | TASK-043、TASK-044 | 已覆盖 |
| REQ-026 | DES-023 | PLAN-007 | TASK-026、TASK-027、TASK-028、TASK-029 | 已覆盖 |
| REQ-027 | DES-024 | PLAN-010 | TASK-045、TASK-046、TASK-047 | 已覆盖 |
| REQ-028 | DES-025 | PLAN-011 | TASK-048、TASK-053 | 已覆盖 |
| REQ-029 | DES-026 | PLAN-011 | TASK-049、TASK-053 | 已覆盖 |
| REQ-030 | DES-026 | PLAN-011 | TASK-050、TASK-053 | 已覆盖 |
| REQ-031 | DES-026 | PLAN-011 | TASK-051、TASK-053 | 已覆盖 |
| REQ-032 | DES-027 | PLAN-011 | TASK-052、TASK-053 | 已覆盖 |
| REQ-033 | DES-028 | PLAN-012 | TASK-054、TASK-055 | 已覆盖 |
| REQ-034 | DES-029 | PLAN-013 | TASK-056、TASK-058 | 已覆盖 |
| REQ-035 | DES-030 | PLAN-013 | TASK-057、TASK-058 | 已覆盖 |
| REQ-036 | DES-031 | PLAN-014 | TASK-059、TASK-060 | 已覆盖 |
| REQ-037 | DES-032 | PLAN-015 | TASK-061、TASK-062、TASK-063 | 已覆盖 |
| REQ-038 | DES-033 | PLAN-016 | TASK-064 | 已覆盖 |
| NFR-001 | DES-001、DES-003、DES-005、DES-006、DES-007、DES-009、DES-010、DES-011、DES-012、DES-014、DES-015、DES-018、DES-019、DES-020、DES-022、DES-026、DES-027、DES-030、DES-031、DES-032、DES-033 | PLAN-001、PLAN-002、PLAN-003、PLAN-004、PLAN-005、PLAN-006、PLAN-007、PLAN-008、PLAN-009、PLAN-011、PLAN-013、PLAN-014、PLAN-015、PLAN-016 | TASK-003、TASK-004、TASK-005、TASK-006、TASK-008、TASK-010、TASK-011、TASK-012、TASK-015、TASK-017、TASK-018、TASK-019、TASK-020、TASK-021、TASK-024、TASK-025、TASK-026、TASK-029、TASK-030、TASK-032、TASK-033、TASK-034、TASK-035、TASK-038、TASK-039、TASK-040、TASK-041、TASK-043、TASK-044、TASK-049、TASK-050、TASK-051、TASK-052、TASK-053、TASK-057、TASK-058、TASK-059、TASK-060、TASK-061、TASK-062、TASK-063、TASK-064 | 已覆盖 |
| NFR-002 | DES-003、DES-004、DES-008、DES-010、DES-020、DES-021、DES-024、DES-025、DES-031、DES-033 | PLAN-001、PLAN-002、PLAN-003、PLAN-005、PLAN-009、PLAN-010、PLAN-011、PLAN-014、PLAN-016 | TASK-003、TASK-005、TASK-009、TASK-010、TASK-016、TASK-017、TASK-020、TASK-023、TASK-041、TASK-042、TASK-044、TASK-045、TASK-046、TASK-047、TASK-048、TASK-053、TASK-059、TASK-060、TASK-064 | 已覆盖 |
| NFR-003 | DES-005、DES-007、DES-008、DES-012、DES-013、DES-017、DES-021、DES-024、DES-026、DES-029 | PLAN-002、PLAN-003、PLAN-004、PLAN-007、PLAN-008、PLAN-009、PLAN-010、PLAN-011、PLAN-013 | TASK-006、TASK-008、TASK-010、TASK-013、TASK-015、TASK-016、TASK-017、TASK-027、TASK-030、TASK-031、TASK-033、TASK-035、TASK-037、TASK-040、TASK-042、TASK-044、TASK-045、TASK-046、TASK-047、TASK-049、TASK-050、TASK-051、TASK-053、TASK-056、TASK-058 | 已覆盖 |
| NFR-004 | DES-001、DES-003、DES-008、DES-010、DES-011、DES-012、DES-023、DES-028 | PLAN-001、PLAN-003、PLAN-005、PLAN-006、PLAN-007、PLAN-012 | TASK-001、TASK-003、TASK-004、TASK-005、TASK-013、TASK-016、TASK-022、TASK-023、TASK-024、TASK-025、TASK-026、TASK-027、TASK-028、TASK-029、TASK-054、TASK-055 | 已覆盖 |
| NFR-005 | DES-013、DES-014、DES-017、DES-024、DES-025、DES-026、DES-029、DES-031 | PLAN-004、PLAN-008、PLAN-010、PLAN-011、PLAN-013、PLAN-014 | TASK-030、TASK-031、TASK-032、TASK-033、TASK-035、TASK-037、TASK-040、TASK-045、TASK-046、TASK-047、TASK-048、TASK-049、TASK-050、TASK-051、TASK-053、TASK-056、TASK-058、TASK-059、TASK-060 | 已覆盖 |
| NFR-006 | DES-016、DES-017、DES-018、DES-019、DES-022、DES-026、DES-027、DES-030 | PLAN-008、PLAN-009、PLAN-011、PLAN-013 | TASK-036、TASK-037、TASK-038、TASK-039、TASK-040、TASK-043、TASK-044、TASK-049、TASK-050、TASK-051、TASK-052、TASK-053、TASK-057、TASK-058 | 已覆盖 |
| NFR-007 | DES-014、DES-015、DES-032 | PLAN-004、PLAN-015 | TASK-030、TASK-032、TASK-033、TASK-034、TASK-035、TASK-061、TASK-062、TASK-063 | 已覆盖 |
| NFR-008 | DES-016、DES-023、DES-028、DES-030 | PLAN-007、PLAN-008、PLAN-012、PLAN-013 | TASK-026、TASK-027、TASK-028、TASK-029、TASK-036、TASK-040、TASK-054、TASK-055、TASK-057、TASK-058 | 已覆盖 |

## 最终验证

- [x] 后端单测、协议、跨进程和浏览器集成通过，保留实际运行记录（见 [docs/final-verification.md](../../docs/final-verification.md)：干净基线 `a61d208` 本机 `pytest` 94 passed / 26 skipped、`test_pi_loop.py` 8 passed / 1 skipped、Playwright 4 份 spec 8 passed / 1 skipped；CI `51766540499` 含真实 PG/pgvector/Redis/RabbitMQ/MinIO 112 passed / 8 skipped、Pi SDK 9 passed）。
- [x] 类型检查、Lint、构建与免 Key 基线通过，旧客户端可用（`pi-runtime` `tsc`、前端 `eslint` / `tsc --noEmit` / `next build --webpack` 均为 exit 0；Demo 幂等初始化连跑 2 次一致；核心基线 14/14 + 2/2 两次一致，`model_calls=0`）。
- [x] 权限、迁移、回执丢失、重启、回滚和故障降级演练完成（自动化单测与 GitHub Actions `51766540499` 真实中间件覆盖通过；注：本机 Docker Desktop 未启动，未在宿主机重复执行 `docker compose --profile full restart worker`）。
- [x] 当版和前序需求与对应验收（全路线 V01–V58） 均有可核对结果，150 条样本目标与实测题数分开统计（免 Key 本地规则 `150/150`、`model_calls=0`；历史 DeepSeek Flash 实模 `14/14` + 2 澄清 + 3 注入修正；`Xingfan-Eval 150` 付费实模未执行 `0/150`；详见 [docs/final-verification.md](../../docs/final-verification.md)）。
- [ ] GitHub 提交号、CI、演示和复现报告一致。正式自动送审依赖 Q1 的业务确认，未确认时维持关闭。（`a61d208` 线上 [ops.teririh.icu](https://ops.teririh.icu/) 与 CI `51766540499` 已核对一致；本轮文档与验证记录尚未提交推送，演示录屏待可选人工补录；正式自动送审维持关闭。）

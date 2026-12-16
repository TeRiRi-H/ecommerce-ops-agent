# 星帆运营 Agent 开发任务

[需求](requirements.md) · [技术方案](design.md) · [实施计划](plan.md) · [任务清单](tasks.md) · [PRD v0.8](../../docs/plans/2026-12-15-xingfan-agent-design.md) · [原路线图](../../docs/superpowers/plans/2026-12-15-xingfan-releases.md)

2026-12-16 · [v1.0](../../docs/v1.0.md)、[v1.1](../../docs/v1.1.md) 和 [v1.2](../../docs/v1.2.md) 共 17 项已完成，后续 12 项待执行，共 29 项。原路线图的 13 项保留为上层任务，下文按独立验收结果细分。任务编号按依赖排序。每版最后一个放行检查须等待该版所有分支完成。

## 使用约定

- 所有复选框表示未来开发状态。路径以仓库为根，服务简称位于 `src/app/services/`，路由位于 `src/app/api/routers/`，前端组件位于 `frontend/src/components/`。具体拟建位置见[模块表](../../docs/plans/xingfan/02-modules.md)和原路线图各任务的文件段。新增路径以 TASK-001 调查清单为准。
- 标为并行的工作仍需满足各自前置条件。每项先准备可区分成功与失败的案例，新增 Python 测试文件用 `python -m pytest -q 文件路径` 运行。浏览器用例在 frontend 安装运行器后执行 `npx playwright test tests/workbench.spec.ts` 或 `npx playwright test tests/delivery.spec.ts`。人工检查记录输入、实际结果和脱敏证据。
- 每项完成条件包括本项验证、更新说明、限定路径提交和推送 GitHub。每版按[共同检查](plan.md)补齐累计验收、迁移及回退记录。任务清单不授予实施或上线权限。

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

## v1.3 · 受限检索与确认记忆

### TASK-018 · 隔离任务经验与当前业务事实

- [ ] 在 tasks 存储与拟建 knowledge/search.py 中分别生成任务内工作摘要、历史任务证据索引和带版本的业务文档段落。先授权再全文和向量检索。
- 追踪至 REQ-011、NFR-001 → DES-009 → PLAN-004，对应原任务 09。
- 前置为 TASK-017。按前置顺序执行。
- 验收时，用同一供应商在两店的冲突制度测试。只返回本店有效版本、文件名和段落。历史退回量不能覆盖当前库存，撤权后原链接失效，未命中明确提示。

### TASK-019 · 交付记忆确认和失效流程

- [ ] 在 knowledge/review.py、知识接口和审核页加入带来源的候选、编辑、确认、驳回、替换与有效期，保留处理人和修订。
- 追踪至 REQ-011、NFR-001 → DES-009 → PLAN-004，对应原任务 09。
- 前置为 TASK-018。按前置顺序执行。
- 新增 tests/test_knowledge.py，输入供应商箱规变更。未确认和已过期版本不可参与建议。确认后与最新采购冲突要求复核。关闭检索后确定性取数仍可用。

## v1.4 · 本地追踪与独立评测

### TASK-020 · 串联本地 Trace 与成本证据

- [ ] 在 evaluation/trace.py 与 RunTrace 视图关联 Task、父子 Run、工具、审批和恢复。按尝试记录引擎、价格版本、耗时、用量、失败类别及证据引用。
- 追踪至 REQ-012、NFR-001、NFR-002 → DES-010 → PLAN-005，对应原任务 10。
- 前置为 TASK-019。可与 TASK-022 并行。
- 验收时，并行两次调查后等待审批再恢复，核对总墙钟、主动时间和等待时间。缺价格保留未知，硬限额无法预留时下一付费调用为零，固定模型故障不切换。

### TASK-021 · 验证可选观测导出

- [ ] 为 evaluation/export.py 增加默认关闭的脱敏事件导出和目的地去重。用测试接收端验证可选接口，外部平台配置保持独立。
- 追踪至 REQ-015、NFR-001 → DES-010 → PLAN-005，对应原任务 10。
- 前置为 TASK-020。可与 TASK-022、TASK-023 并行。
- 新增 tests/test_trace.py，断开后重复投递相同事件，核对本地结果、有效接收数和账本。无新增业务动作、费用、认证头或私有消息。

### TASK-022 · 冻结业务评测集与复核清单

- [ ] 依据 agent_eval.py 和 PRD §8.1 在拟建 evals/xingfan/manifest.json 登记唯一 ID、场景族、数据快照、参考答案、评分规则和复核状态。现有样本复核去重后方可纳入。
- 追踪至 REQ-012、NFR-004 → DES-010 → PLAN-005，对应原任务 11。
- 前置为 TASK-019。可与 TASK-020、TASK-021 并行。
- 验收时，按 PRD 原类别顺序核对 25、15、20、15、10、10、15、15、10、15，共 150 条。重复运行不新增样本，跨集同族和缺参考答案均阻止放行。

### TASK-023 · 建立独立评分和配对报告

- [ ] 扩展 scripts/evaluate_agent.py、evaluation/scoring.py、实验接口和 EvalDrawer。区分规则、替身、实模与故障注入，输出逐题报告、首次通过和最终完成分母、耗时分位与缺项。
- 追踪至 REQ-012、NFR-002、NFR-004 → DES-010 → PLAN-005，对应原任务 11。
- 前置为 TASK-020、TASK-022。可与 TASK-021 并行。
- 新增 tests/test_benchmark.py。分别注入 53 件错量、漏报到货风险和越权写入，得到不同错误。独立模型不能改写硬失败，人工处置有记录。缺题、污染和模型故障不产生完整通过报告。

## v1.5 · 受控 RSI

### TASK-024 · 从失败证据生成可审查的候选

- [ ] 以 evaluation 失败项和 skills_registry.py 固定版本为输入，在 improvement/candidates.py 生成单个 Prompt 或 Skill 文本差异。排除数据、工程和运行故障，限制轮数与成本。
- 追踪至 REQ-013、NFR-001、NFR-004 → DES-011 → PLAN-006，对应原任务 12。
- 前置为 TASK-021、TASK-023。按前置顺序执行。
- 验收时，对比缺到货字段、服务断线与有日期却漏查三种轨迹。只有最后一种可进入人工确认的开发集。下一轮引用上一轮反馈，无改善或预算耗尽停止，禁止修改权限或评分答案。

### TASK-025 · 执行冻结验收、单店发布和回滚

- [ ] 在 improvement/releases.py、候选审核接口与 Compare 页面展示版本摘要、配对差异、拒绝原因和批准人。隔离独立验收答案，原子比较基线后切换单店指针。
- 追踪至 REQ-013、NFR-001、NFR-004 → DES-011 → PLAN-006，对应原任务 12。
- 前置为 TASK-024。按前置顺序执行。
- 新增 tests/test_releases.py。旧 16 题完整且无退化，独立题至少修复一项且无新增硬错误。缺题、改内容或基线变化均拒绝。人工批准 A 店，核对 B 店和历史不变，再回滚并检查下一轮基线。

## v1.6 · 公开演示、Full 与 Benchmark

### TASK-026 · 交付只读四场景和访客隔离

- [ ] 在公开入口和 workbench.py 服务端限制写入与付费调用。四场景标识规则试算、合成回放或脱敏实测，展示数据日期和版本。
- 追踪至 REQ-014、NFR-001、NFR-004 → DES-012 → PLAN-007，对应原任务 13。
- 前置为 TASK-025。可与 TASK-027、TASK-028 并行。
- 新增 frontend/tests/delivery.spec.ts。无登录遍历四场景和重置，两个访客互不影响。使用模拟请求头测试付费拦截，检查服务端调用记录和数据库均无业务变更。

### TASK-027 · 从空环境验证 Full 启动和恢复

- [ ] 扩展 docker-compose.yml、DEPLOY.md 和拟建 scripts/initialize_sandbox.py。隔离服务配置、数据卷与健康检查，明确无 Key 时的可用路径。
- 追踪至 REQ-014、NFR-003、NFR-004 → DES-012 → PLAN-007，对应原任务 13。
- 前置为 TASK-025。可与 TASK-026、TASK-028 并行。
- 验收时，在干净环境依部署说明启动两次，重复装载后导入批次、用户、任务和审批历史均保留。重启 Worker，主管批准后只恢复一次。核对无企业 ERP 与外部观测仍可演示。

### TASK-028 · 独立复现基线并接入普通 CI

- [ ] 在 scripts/evaluate_agent.py 和 .github/workflows/ci.yaml 增加无密钥复现、脚本重复初始化与冒烟检查。实模实验另行启用并限制费用。
- 追踪至 REQ-014、NFR-004 → DES-012 → PLAN-007，对应原任务 13。
- 前置为 TASK-025。可与 TASK-026、TASK-027 并行。
- 验收时，在无前端、无真实 ERP 环境两次执行 python scripts/evaluate_agent.py --out tmp/rules.json，保留各次副本。逐题业务结果一致，报告可追溯。常规作业未调用付费模型。

### TASK-029 · 核验交付入口与证据

- [ ] 更新中英文 README、DEPLOY.md、API 说明、架构与时序图、脱敏报告和演示视频。逐项标明产品版本、数据性质与限制。
- 追踪至 REQ-014、NFR-001、NFR-004 → DES-012 → PLAN-007，对应原任务 13。
- 前置为 TASK-026、TASK-027、TASK-028。按前置顺序执行。
- 验收时，用同一提交从三个入口逐步复核。检查链接、视频中的一次恢复、CI 记录和报告版本，无凭据泄漏。逐版 V01 至 V35 有实际结果，未执行项不得标通过。

## 覆盖矩阵

各列汇总同一需求涉及的决策、版本和任务。逐项依赖见上文，主决策以[技术方案](design.md)为准。已覆盖仅指有任务负责。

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
| NFR-001 | DES-001、DES-003、DES-005、DES-006、DES-007、DES-009、DES-010、DES-011、DES-012 | PLAN-001、PLAN-002、PLAN-003、PLAN-004、PLAN-005、PLAN-006、PLAN-007 | TASK-003、TASK-004、TASK-005、TASK-006、TASK-008、TASK-010、TASK-011、TASK-012、TASK-015、TASK-017、TASK-018、TASK-019、TASK-020、TASK-021、TASK-024、TASK-025、TASK-026、TASK-029 | 已覆盖 |
| NFR-002 | DES-003、DES-004、DES-008、DES-010 | PLAN-001、PLAN-002、PLAN-003、PLAN-005 | TASK-003、TASK-005、TASK-009、TASK-010、TASK-016、TASK-017、TASK-020、TASK-023 | 已覆盖 |
| NFR-003 | DES-005、DES-007、DES-008、DES-012 | PLAN-002、PLAN-003、PLAN-007 | TASK-006、TASK-008、TASK-010、TASK-013、TASK-015、TASK-016、TASK-017、TASK-027 | 已覆盖 |
| NFR-004 | DES-001、DES-003、DES-008、DES-010、DES-011、DES-012 | PLAN-001、PLAN-003、PLAN-005、PLAN-006、PLAN-007 | TASK-001、TASK-003、TASK-004、TASK-005、TASK-013、TASK-016、TASK-022、TASK-023、TASK-024、TASK-025、TASK-026、TASK-027、TASK-028、TASK-029 | 已覆盖 |

## 最终验证

- [ ] 后端单测、协议、跨进程和浏览器集成通过，保留实际运行记录。
- [ ] 类型检查、Lint、构建与免 Key 基线通过，旧客户端可用。
- [ ] 权限、迁移、回执丢失、重启、回滚和故障降级演练完成。
- [ ] 所有需求与 V01–V35 均有可核对结果，150 条样本目标与实测题数分开统计。
- [ ] GitHub 提交号、CI、演示和复现报告一致。正式自动送审依赖 Q1 的业务确认，未确认时维持关闭。

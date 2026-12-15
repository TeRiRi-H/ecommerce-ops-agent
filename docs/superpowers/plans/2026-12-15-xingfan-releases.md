# 星帆 v1.0–v2.0 分版本开发路线图与任务清单

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**目标**　每个版本能够单独演示一个可验证的经营结果。以下任务尚未实施，版本号用于规划，不代表已发布的 Git 标签。

**架构**　沿用 Python 模块化单体，新增独立 Pi 运行时与只读 ERP MCP。业务动作由服务端统一授权，数据与恢复状态持久化。先跑通调查和审批，再扩展记忆、评测和改进。

**技术栈**　Next.js、FastAPI、DuckDB、SQLGlot、Pi Agent Core、PostgreSQL、pgvector、Redis、MCP、Docker Compose。

**规格**　[PRD v0.8](../../plans/2026-12-15-xingfan-agent-design.md) · [系统架构](../../plans/xingfan/01-architecture.md) · [文件职责](../../plans/xingfan/02-modules.md) · [数据](../../plans/xingfan/03-data.md) · [状态](../../plans/xingfan/04-runtime.md) · [API](../../plans/xingfan/05-api.md) · [页面](../../plans/xingfan/06-workbench.md)

## 全局约束

- 现有 Python 3.11+ 和 Next.js 工作台可以独立运行。Full 的 Node.js 版本按选定 Pi SDK 依赖锁定。仅原生规则的回归无需模型密钥。
- 版本间沿用同一店铺范围、审批人权限和单据版本约束。禁止以切换引擎、子 Agent、重试或回放扩大授权。
- Demo 保留免 Key 模式。真实模型、真实 SDK 配替身、规则、回放和故障注入分别报告。人工确认前不发布候选，不触发真实采购。
- 采购总额是否含税费和运费仍待业务确认。按明确单价计算的沙箱样例可验证边界，费用口径不确定时不启用正式自动送审。
- 路径相对于仓库根目录。下文的接口为建议签名。测试文件、服务和命令指向计划中的交付物。开始实现前确认当前分支与未提交文件归属，逐项合入，不覆盖早期工作。
- 每个任务完成后，限定路径提交并推送当前工作分支，在 GitHub 核对提交。每版还需更新运行说明、演示步骤、已知限制和回退方式。远端有更新时先对比，禁止强制覆盖。

## 复核重点

1. 同名商品与榜尾同额可能导致误配，任务 01 验证按商品 ID 匹配和稳定排序。
2. 并发委派可能同时占用最后一个配额，任务 04 验证总预算。
3. 部分到货或重复导入可能引发重复扣减，任务 06 核对批次和剩余量。
4. 写入成功但回执丢失可能重复送审，任务 08 验证原单、额度与恢复事件。
5. 已评测候选修改后沿用旧报告可能误发布，任务 12 绑定内容摘要和当前版本。

## 每个版本的共同检查

从仓库根目录、已安装依赖的环境运行以下命令。任务中的定向测试先失败，再通过。若失败原因是缺少依赖或命令不可用，先恢复测试环境，不能把环境错误当成功能缺失的证据。

```bash
python -m pytest -q tests
python scripts/evaluate_agent.py --out tmp/rules.json
npm --prefix frontend run lint
npm --prefix frontend run build
git diff --check
```

后端测试与前端检查均应通过，基线报告应完整覆盖原有 14 道取数题与 2 道澄清题。任务 03 首先在 frontend 安装和配置 Playwright 测试运行器，使用隔离数据库与本地测试服务。浏览器测试从 frontend 目录执行。测试凭据与本地输出不得入库。

---

## v1.0 · 智能工作台与 Pi 只读调查

**现场演示**　查热销与库存，证明同店同 SKU 交集，区分空集与超时。

**对应验收**　V01、V04、V05、V09、V16。

### 任务 01 · 同名 SKU、空集与金额核对

**文件**　修改 `src/app/services/agent_runner.py`、`src/app/services/agent_eval.py`，新增 `src/app/services/planning/coverage.py`。

**交付接口**　`match_stock(store_id: str, ranked: list[dict], alerts: list[dict]) -> dict`。

- [ ] 在 `tests/test_coverage.py` 写入 `test_same_name_distinct_ids`。预期行为如下。同店两款同名商品仅 P103 在预警清单，返回 P103。榜尾同额按 ID 稳定排序。缺 ID 或缺日不得报告空集。
- [ ] 运行 `python -m pytest -q tests/test_coverage.py::test_same_name_distinct_ids`，确认新增断言能暴露当前缺口。
- [ ] 返回状态、命中 ID 与缺失项。生产与参考 SQL 分开按 ID 汇总，保留旧展示字段。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

### 任务 02 · Pi 与基础 Harness 的只读步骤

**文件**　新增 `pi-runtime/src/loop.ts`、`src/app/services/runtime/pi.py`、`src/app/services/harness/gateway.py`，修改 `src/app/services/tool_agent.py`。

**交付接口**　`run_pi(request: dict) -> AsyncIterator[tuple[str, dict]]`。

- [ ] 在 `tests/test_pi_loop.py` 写入 `test_observe_then_continue`。预期行为如下。真实 SDK 配受控模型先查销量，再读观察后查库存。第四个工具不执行，另一店铺未被访问，取消后不再调度。
- [ ] 运行 `python -m pytest -q tests/test_pi_loop.py::test_observe_then_continue`，确认新增断言能暴露当前缺口。
- [ ] 建议内部采用受限 HTTP 流与工具回调，按 run_id 和 call_id 对应。保留原有工具签名，网关校验后调用，输出与旧 SSE 兼容。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

### 任务 03 · 工作台首页和看板往返

**文件**　修改 `frontend/src/app/page.tsx`、`frontend/src/components/ChatWindow.tsx`、`frontend/src/components/Operations.tsx`，新增 `frontend/src/features/workbench/TaskSummary.tsx`。

**交付接口**　`TaskSummary({status, matchedIds, evidence}: SummaryProps)`。

- [ ] 在 `frontend/tests/workbench.spec.ts` 写入 `dashboard_round_trip`。预期行为如下。从首页查数、切频道、带条件调查再返回，仍选中原渠道。无 Key 也能使用本地路径，公开预览没有写入动作。
- [ ] 从 frontend 目录运行 `npx playwright test tests/workbench.spec.ts -g dashboard_round_trip`，确认新增断言能暴露当前缺口。
- [ ] 用现有店铺和对话状态显示结果，切店清除旧结果。为前端补充 Playwright 测试入口与浏览器配置。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。关闭 Pi 后还可运行原本地路径。

## v1.1 · 多 Agent、声明式 Skills、任务中心

**现场演示**　对比简单问数和并行调查，查看父子轨迹及显式降级。

**对应验收**　V03、V17、V23、V24。

### 任务 04 · 版本化技能与按角色委派

**文件**　新增 `src/app/services/runtime/supervisor.py`、`src/app/services/runtime/skills.py`、`skills/inventory-review/SKILL.md`，修改 `src/app/services/skills_registry.py`。

**交付接口**　`plan_steps(goal: dict, catalog: list[dict]) -> list[dict]`。

- [ ] 在 `tests/test_supervisor.py` 写入 `test_fanout_budget`。预期行为如下。简单问数没有子 Run，复合任务最多三个只读子 Agent。子步骤同时申请最后一个配额时只有一个成功。
- [ ] 运行 `python -m pytest -q tests/test_supervisor.py::test_fanout_budget`，确认新增断言能暴露当前缺口。
- [ ] 按 PRD 第 7 节逐项登记技能，先目录后正文。输出步骤、必需证据、工具范围，限制委派深度为 1。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

### 任务 05 · 后台任务、角色绑定与事件续读

**文件**　新增 `src/app/api/routers/tasks.py`、`src/app/services/tasks/store.py`、`src/app/worker.py`、`src/app/services/runtime/models.py`、`frontend/src/features/tasks/TaskDetail.tsx`，修改 `server.py`。

**交付接口**　`append_event(task_id: str, run_id: str, kind: str, payload: dict) -> int`。

- [ ] 在 `tests/test_task_stream.py` 写入 `test_resume_cursor_and_fallback`。预期行为如下。两次订阅从 seq=16 后均只收到 17 及以后。主模型限流时只有合格备选可接管，新增库存模型绑定不污染旧任务。
- [ ] 运行 `python -m pytest -q tests/test_task_stream.py::test_resume_cursor_and_fallback`，确认新增断言能暴露当前缺口。
- [ ] 按任务分配序号。数据库持久化、Redis 唤醒、服务端角色裁剪。一个 DeepSeek 绑定可供四个角色继承。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。停用委派后仍能查看已记录的任务。

## v1.2 · ERP MCP、补货、授权与审批恢复

**现场演示**　从 P103 试算到成单，重启后沿原单完成复核。

**对应验收**　V02、V06–V08、V10–V12、V18–V22、V25。

### 任务 06 · 可复现的 ERP MCP 沙箱与导入

**文件**　新增 `erp-mcp/server.py`、`erp-mcp/sources.py`、`src/app/services/tools/erp.py`、`src/app/api/routers/supply.py`、`frontend/src/features/supply/ImportPreview.tsx`。

**交付接口**　`read_supply(store_id: str, batch_id: str, product_ids: list[str]) -> dict`。

- [ ] 在 `tests/test_erp_integration.py` 写入 `test_batch_source_isolation`。预期行为如下。通过真实 MCP 客户端和沙箱服务查询部分到货，扣除取消量。重复导入不叠加，错误批次不启用，断开时不混用沙箱。
- [ ] 运行 `python -m pytest -q tests/test_erp_integration.py::test_batch_source_isolation`，确认新增断言能暴露当前缺口。
- [ ] 只读工具按店铺和批次返回供应商、报价、箱规、在途、预计时间和覆盖范围，未知与确认为零分开。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

### 任务 07 · 试算与可控送审

**文件**　修改 `src/app/api/routers/plans.py`、`frontend/src/components/Restock.tsx`，新增 `src/app/services/planning/quote.py`、`src/app/services/harness/grants.py`。

**交付接口**　`check_submission(grant: dict, revision: dict, now: datetime) -> dict`。

- [ ] 在 `tests/test_delegation.py` 写入 `test_pack_and_amount_boundary`。预期行为如下。P103 净需 53、建议 60。单价 5000 分恰达限额，5001 分超 60 分。过期、撤销、复核改量或单款上限 55 件均阻止自动送审。
- [ ] 运行 `python -m pytest -q tests/test_delegation.py::test_pack_and_amount_boundary`，确认新增断言能暴露当前缺口。
- [ ] 输出允许结果、原因和差额。只读禁止写入，默认协作停在草稿。若本地已有试算实现，先核对并复用，避免重复公式。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

### 任务 08 · 审批恢复与重复投递

**文件**　新增 `src/app/services/tasks/recovery.py`、`src/app/services/planning/receipts.py`、`frontend/src/features/tasks/ApprovalDetail.tsx`，修改 `src/app/worker.py`。

**交付接口**　`resume_task(task_id: str, event_id: str) -> dict`。

- [ ] 在 `tests/test_resume.py` 写入 `test_lost_receipt_after_commit`。预期行为如下。事务提交后断开、重启 Worker、重复消费。原单只提交一次，额度只计一次。退回后旧授权失效，人工草稿不得覆盖。
- [ ] 运行 `python -m pytest -q tests/test_resume.py::test_lost_receipt_after_commit`，确认新增断言能暴露当前缺口。
- [ ] 同库提交业务动作与待投递记录。按动作回执查重，恢复前复核权限、版本和库存。手机和桌面核对同一版本。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。关闭代办写入仍可人工处理已送审单据。

## v1.3 · 知识库、任务记忆与确认

**现场演示**　引用有效采购制度，驳回或替换过期记忆。

**对应验收**　V13。

### 任务 09 · 检索与记忆确认

**文件**　新增 `src/app/services/knowledge/search.py`、`src/app/services/knowledge/review.py`、`src/app/api/routers/knowledge.py`、`frontend/src/features/knowledge/Review.tsx`。

**交付接口**　`retrieve(store_id: str, actor_id: str, query: str, as_of: datetime) -> list[dict]`。

- [ ] 在 `tests/test_knowledge.py` 写入 `test_confirmed_memory_scope`。预期行为如下。同一供应商跨店资料、旧版制度、驳回记忆均不进入正式建议。授权店铺返回当前版本、段落和确认人。
- [ ] 运行 `python -m pytest -q tests/test_knowledge.py::test_confirmed_memory_scope`，确认新增断言能暴露当前缺口。
- [ ] 先过滤权限和版本，再组合全文与向量结果。历史任务只保留允许引用的证据，记忆不覆盖最新业务事实。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。禁用检索不影响确定性查询。

## v1.4 · 本地 Trace、Xingfan-Eval、可选外部观测

**现场演示**　从失败题回到工具证据，独立复现冻结基线。

**对应验收**　V26–V31。

### 任务 10 · 本地追踪与可选导出

**文件**　新增 `src/app/services/evaluation/trace.py`、`src/app/services/evaluation/export.py`、`frontend/src/features/observability/RunTrace.tsx`。

**交付接口**　`record_span(run_id: str, event: dict) -> str`。

- [ ] 在 `tests/test_trace.py` 写入 `test_export_outage_no_replay`。预期行为如下。模拟外部观测不可达及恢复重投，本地轨迹连续、无重复费用或业务动作。审批等待与并行耗时不重复相加。
- [ ] 运行 `python -m pytest -q tests/test_trace.py::test_export_outage_no_replay`，确认新增断言能暴露当前缺口。
- [ ] 写入本地脱敏字段，按目的地和事件 ID 投递。外部观测默认关闭，未返回费用不填零。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

### 任务 11 · 冻结评测集与独立评分

**文件**　新增 `evals/xingfan/manifest.json`、`src/app/services/evaluation/scoring.py`，修改 `scripts/evaluate_agent.py`、`frontend/src/components/EvalDrawer.tsx`。

**交付接口**　`score_case(case: dict, trace: list[dict]) -> dict`。

- [ ] 在 `tests/test_benchmark.py` 写入 `test_incomplete_suite_blocks_gate`。预期行为如下。未运行题、重复题、跨集同族、未知成本、固定模型故障单列。错误补货量不能被语言评分覆盖。
- [ ] 运行 `python -m pytest -q tests/test_benchmark.py::test_incomplete_suite_blocks_gate`，确认新增断言能暴露当前缺口。
- [ ] 保留旧 16 道规则基线。逐类完成 PRD 第 8.1 节的 150 条唯一复核样本，独立记分、核对总数和参考答案，提供逐题机器可读结果。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。外部观测故障不能中断本地任务。

## v1.5 · Prompt 与 Skill 受控改进

**现场演示**　演示一次拒绝、一次单店批准与一次回滚。

**对应验收**　V14、V15。

### 任务 12 · 候选生成、批准与回滚

**文件**　新增 `src/app/services/improvement/candidates.py`、`src/app/services/improvement/releases.py`、`src/app/api/routers/improvement.py`、`frontend/src/features/improvement/Compare.tsx`。

**交付接口**　`review_candidate(candidate_id: str, report_id: str, actor_id: str, decision: str) -> dict`。

- [ ] 在 `tests/test_releases.py` 写入 `test_stale_report_no_publish`。预期行为如下。候选触碰权限或出现新增业务错误被拒。更改已测版本不能沿用报告。A 店发布再回滚时 B 店与历史记录不变。
- [ ] 运行 `python -m pytest -q tests/test_releases.py::test_stale_report_no_publish`，确认新增断言能暴露当前缺口。
- [ ] 仅允许 Prompt 和 Skill 文本差异。开发集限次迭代，冻结候选后独立验收，人工批准并比较当前基线后更新版本。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。回滚恢复上一已批准版本，保留候选历史。

## v1.6 · 公开演示、本地完整部署与实验交付

**现场演示**　从全新环境核对三种使用入口、文档、视频和自动检查。

**对应验收**　V32–V35。

### 任务 13 · 三种交付入口与冒烟验收

**文件**　修改 `README.md`、`DEPLOY.md`、`docker-compose.yml`、`.github/workflows/ci.yaml`，新增 `README.en.md`、`docs/api.md`、`frontend/src/features/demo/Scenes.tsx`、`scripts/initialize_sandbox.py`。

**交付接口**　`initialize_sandbox(dataset_version: str, store_id: str) -> dict`。

- [ ] 在 `frontend/tests/delivery.spec.ts` 写入 `public_replay_is_read_only`。预期行为如下。四个公开场景可重置且没有写入或付费调用。切换使用新环境时重复初始化保留原审批单，离线基线能独立复现。
- [ ] 从 frontend 目录运行 `npx playwright test tests/delivery.spec.ts -g public_replay_is_read_only`，确认新增断言能暴露当前缺口。
- [ ] 先验公开只读，再验 Full 重启和 Benchmark 独立入口。补齐中英文说明、图示、脱敏报告和演示视频，普通 CI 不调用付费模型。
- [ ] 复跑上述定向测试并核对业务结果，要求全部通过。
- [ ] 更新相关演示说明，只提交本任务文件，推送后核对远端提交。

**版本放行**　完成本节演示、对应验收和共同检查，保存可复现的输入、输出与提交号。从干净环境复核三个入口，不把演示回放记作实测。

## v2.0 · 长期 Mission、主动巡检、营销运营

**现场演示**　试验定时与事件触发、模拟采购跟踪、动态路由和跨周期复盘。

**对应验收**　需连续业务数据与独立验收方案。

v2.0 是下一阶段方向。先解决三个业务前提，再确定开发任务。

- [ ] 明确 Mission 的观测窗口、目标分母、基线和用户暂停条件。验证连续库存和到货记录可覆盖完整周期。
- [ ] 用模拟事件验证重复触发、时区和错过调度后的补偿。任务执行前重新核对店铺、审批和预算。
- [ ] 营销试验需要成本、折扣、活动时间和效果基线。先交付建议与复盘，不在首版自动改价或投放。动态路由另做同题对照实验。

真实 ERP 写入、外部付款和自动采购不在此路线图的默认授权范围。

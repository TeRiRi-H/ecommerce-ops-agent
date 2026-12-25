# 星帆 · 电商经营 Agent & Text2SQL 工作台

**v1.0–v2.3 电商经营 Agent 平台**　[在线演示（v2.3 只读 Preview）](https://ops.teririh.icu/) · [场景回放](https://ops.teririh.icu/?view=demo) · [CRM 客户](https://ops.teririh.icu/?view=crm) · [营销收件箱](https://ops.teririh.icu/?view=campaigns) · [工作流画布](https://ops.teririh.icu/?view=workflows) · [开发者中心](https://ops.teririh.icu/?view=developer) · [制度与记忆](https://ops.teririh.icu/?view=knowledge) · [任务中心](https://ops.teririh.icu/?view=tasks)

[English](README.en.md) · [部署手册](DEPLOY.md) · [架构与时序](docs/architecture.md) · [API 参考](docs/api.md) · [最终验证记录](docs/final-verification.md) · [SDD 任务清单（64/64）](.sdd/xingfan-agent/tasks.md)

## 版本演进与交付清单（v1.0–v2.3 + v3.0 评审）

| 版本 | 核心能力 | 持久化与运行形态 | 说明 |
| --- | --- | --- | --- |
| v1.0 | 经营工作台与只读 Pi 调查（`TASK-001`–`005`） | DuckDB 只读沙箱 + 可选 Node 24 Pi | [docs/v1.0.md](docs/v1.0.md) |
| v1.1 | 多 Agent 角色、声明式 Skills 与任务中心（`TASK-006`–`010`） | Full PostgreSQL + Redis + Worker | [docs/v1.1.md](docs/v1.1.md) |
| v1.2 | 只读 ERP MCP、补货委托与审批恢复（`TASK-011`–`017`） | Full PostgreSQL + stdio ERP MCP | [docs/v1.2.md](docs/v1.2.md) |
| v1.3 | 制度检索、记忆确认与定时复查（`TASK-030`–`035`, `018`–`019`） | Full PG/pgvector + Redis + RabbitMQ + MinIO + APScheduler + OTel | [docs/v1.3.md](docs/v1.3.md) |
| v1.6 | 本地 Trace、`Xingfan-Eval` 150 基准、受控 RSI 与隔离交付（`TASK-020`–`029`） | Full PostgreSQL（rev 9–10）+ 冻结清单 | [docs/v1.6.md](docs/v1.6.md) |
| v1.4 | 隔离业务模拟器、CRM 客户账本与 RFM 分群（`TASK-036`–`040`） | 隔离内存态 Demo 账本（重启重置） | [docs/v1.4.md](docs/v1.4.md) |
| v1.5 | 八角色注册、并行 Blackboard 重规划与选客营销草案（`TASK-041`–`044`） | 隔离内存态 Demo 展示 | [docs/v1.5.md](docs/v1.5.md) |
| v1.7 | 声明式工作流编译器、锁版审批与日报模板（`TASK-045`–`047`） | 隔离内存态 Demo 展示 | [docs/v1.7.md](docs/v1.7.md) |
| v1.8 | 主动任务收件箱、营销活动账本、A/B 闭环与三视角入口（`TASK-048`–`053`） | 隔离内存态 Demo 展示 | [docs/v1.8.md](docs/v1.8.md) |
| v2.0 | React Flow 可视化工作流画布、试跑与回滚（`TASK-054`–`055`） | 隔离内存态 Demo 展示 | [docs/v2.0.md](docs/v2.0.md) |
| v2.1 | VIP 退款关怀（C）、受限开发者中心与隔离故障实验室（`TASK-056`–`058`） | 隔离内存态 Demo 展示 | [docs/v2.1.md](docs/v2.1.md) |
| v2.2 | 自然语言工作流草稿生成与每周经营报告（D）（`TASK-059`–`060`） | 隔离内存态 Demo 展示 | [docs/v2.2.md](docs/v2.2.md) |
| v2.3 | Advanced 可插拔检索投影与 Prometheus/Loki/Langfuse 适配（`TASK-061`–`063`） | 可选 Profile，默认关闭 | [docs/v2.3.md](docs/v2.3.md) |
| v3.0 候选 | 长期 Mission 与外部 A2A 信任边界（`TASK-064`） | 仅书面评审，无运行时改动 | [评审稿](docs/plans/2026-12-25-v3-mission-a2a-review.md) |

> v1.0–v1.3 与 v1.6 已在 CI 中接入真实 PostgreSQL/pgvector、Redis、RabbitMQ 与 MinIO 验证持久化与恢复；v1.4–v1.5 与 v1.7–v2.3 展示模块采用隔离内存态存储（`src/app/modules/*`），适合功能展示与回放。

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.116%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16.2-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-Embedded-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![sqlglot](https://img.shields.io/badge/SQL_Guard-sqlglot_AST-4F46E5)](https://sqlglot.com/)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](./LICENSE)

**一家店本周多卖了 3,517 元，增长来自哪里？哪些商品需要补货？**

星帆用三家模拟店铺的订单、商品与库存做经营复盘。先看渠道增减额，进入商品明细，再把低库存商品整理成补货单，由运营提交、主管审批。查询可展开 SQL 和结果行，审批可回看每版数量和操作记录。无需 API Key 即可运行，接入支持工具调用的 OpenAI 兼容模型后，可让模型选择查询、诊断和库存工具。

![经营概览，按渠道拆分 GMV 变化并查看商品明细](docs/overview.png)

> 截图取自 2026-12-13 的本地模拟数据，日期与金额随沙箱初始化变化。[在线演示](https://ops.teririh.icu/) 运行 v2.3 只读 Preview 模式（免登录、免 Key、零付费调用、零共享写入）。仅在本地或可信 HTTPS 环境配置自己的密钥。

## 两分钟走完一次经营复盘

1. 打开 **经营概览**，切换成交额、支付订单、退款金额和访客人次。实线与虚线分别是最新 7 天和前 7 天，同一位置对应相同星期。
2. 在 **渠道贡献** 中选择抖音小店。截图中的微信小程序成交额最高，却减少了 3,859 元。抖音增加 6,248 元，天猫增加 1,128 元，三者合计正好增加 3,517 元。
3. 点击 **追问量价变化**，比较订单量与客单价的贡献。回到概览，勾选 **仅看低库存**，点击某行的 **复核补货**。
4. 对照全店销量、现货与安全库存调整数量。填 0 可排除一行，点 **保存草稿** 后刷新页面检查数量，再点 **提交审批**。本地开发环境可切换为 **演示主管** 退回或通过。**经营日报** 可下载 Markdown。
5. 在 **智能工作台** 试问“昨天的 GMV 和订单数是多少？”或“最近 30 天各渠道成交占比”。在 **数据与验证** 查看表结构、验证查询边界或运行 Eval。

![主管复核重新提交的补货单，右侧可回看每一版](docs/approval.png)

## 从问数到审批

在智能工作台选择渠道并点击“开始调查”。若发现预警款，点 **打开补货计划** 进入全店人工复核。库存工具只能查询，保存和审批由用户操作。也可从经营概览或日报进入同一页面。

1. **运营** 把首款数量改成 36 件，备注“周末上新”，保存草稿后提交。数量和库存快照随每一版写入 SQLite，未保存的输入只留在当前页面。
2. **主管** 填写“已有 8 件在途，请扣除后重提”，选择退回。这里的在途数来自人工备注，系统没有对接采购数据。
3. **运营** 改成 28 件、重提。**主管** 在操作记录里对照前后两版，回到最新版通过审批。可从历史补货单中再次打开，下载已通过的 CSV。

每店同时保留一张未结单。仅创建人可编辑或作废草稿与退回单。待审批时锁定数量，退回必须有原因。服务端在 SQLite 写事务中比对单号和版本，重复请求或旧版本写入返回 HTTP 409。与已通过单据的库存快照和数量完全相同也会被拒绝。保存、提交和通过前会按当前店铺重算预警商品，库存或数据日期变化时需刷新，由运营重新核对。审批结果只保存在工作台，不下采购单，也不回写库存。

### 演示模式与账号模式

| 运行条件 | 访问方式 |
| --- | --- |
| 开发环境，auto 且无账号 | 顶部可切换演示运营和演示主管，共用演示记录。仅用于本地模拟。 |
| 生产环境，auto 且无账号 | 公开预览模拟数据与导出，不能写补货单，无演示角色切换。 |
| WORKBENCH_MODE=accounts 或已有账号 | 必须登录。按服务端账号分配店铺和角色，演示角色请求头无效，账号单据与演示单据分开。 |

安装后端依赖后，在项目根目录、与后端相同的虚拟环境和数据库路径下运行以下命令。Windows PowerShell 先执行 `$env:PYTHONPATH="src"`，macOS 或 Linux 先执行 `export PYTHONPATH=src`。两次创建时分别输入至少 12 位密码，随后刷新浏览器。创建首个账号就会关闭免登录入口。可用两个独立浏览器窗口分别登录操作。

```bash
python -m app.services.accounts ops operator store_001
python -m app.services.accounts lead reviewer store_001 store_002
```

账号版部署请显式设置 `WORKBENCH_MODE=accounts`，为 SQLite 配置持久卷，限制跨域来源并使用 HTTPS。Docker Compose 可在命令前加 `docker compose exec backend`。密码使用独立盐值和 scrypt，服务端保存会话令牌摘要，浏览器令牌保存在当前标签页的 sessionStorage，8 小时过期或退出失效。该实现面向单机样例，未接入企业 SSO、外部采购或生产商家数据。

## 智能工作台与工具调用

在「智能工作台」选择 **经营 Agent**，试试以下两条路径。

- 输入“查看抖音小店的成交额”。系统追问日期，选择“昨天”，再问“那天猫呢？”和“换成近 7 天”。每轮只传递店铺、任务、时间、渠道和待澄清字段，不保存原始聊天记录。清空对话、离开问数或换店会重置条件。
- 输入“先查近 7 天热销商品，再看哪些商品需要补货”。展开取数依据，核对商品销量和补货量来自哪些查询。无 Key 时使用本地规则，配置模型时通过 [Tool Calling](https://api-docs.deepseek.com/guides/tool_calls/) 选择工具。

![先确认时间，再切换渠道的多轮对话](docs/agent.png)

**可选工具**包括成交概览、渠道占比、热销商品、会员分层、GMV 诊断、补货排查和经营日报。服务端先解析可识别的条件，遇到关键字段不全或歧义时返回选择项。模型根据问题与条件选择工具，服务端用 Pydantic 校验参数，执行受约束的查询，将结果作为 tool 消息回传给模型。模型可继续调用其他工具或结束。

- 每个请求最多 4 轮模型调用、3 个已执行工具。允许一次参数修正，未知工具直接终止。工具不接收 SQL 或店铺 ID。数字结论由程序根据结果行组装，模型自由文本不作为金额依据。
- 前端通过 SSE 展示工具参数、查询、结果与修正提示。实际调用失败会标记错误或部分完成，不用规则结果替代模型实测。**单次问数 / Text2SQL** 仍保留原来的单轮 SQL 生成与字段绑定修正路径。

## 真实模型评测

在 **Eval 回归 → DeepSeek 实测报告** 查看[逐题记录](frontend/src/lib/eval-report.json)。页面展示一次脱敏的历史运行，打开页面不会调用外部模型。

| 实验 | 结果 | 含义 |
| --- | --- | --- |
| DeepSeek Flash 常规取数 | 首次 14/14，最终 14/14 | 28 次模型请求，39,994 tokens。逐题耗时 P95 为 3,071 ms，包含查询和模型往返。常规题未触发修正。 |
| 参数澄清 | 2/2 | 由服务端规则处理，未调用模型。 |
| 独立故障注入 | 3 次错误均被拦截，修正后 3/3 通过 | 人为修改模型首次返回的时间、渠道或参数集合，再让真实模型修正。另计 9 次请求、12,175 tokens。 |

固定模拟数据截止 2026-12-13。评分比较工具集合，并用独立参考 SQL 核对关键金额、订单数、商品或补货量。两道追问题使用预设的上一轮条件。首次通过要求最终结果正确且没有发生工具校验错误，最终通过允许一次校正。这是小样本功能回归，未评估开放域生成质量，也不能把故障注入的恢复率视作自然问答准确率提升。

在仓库根目录运行以下命令。默认走本地规则。带 `--live` 的命令会消耗模型额度，需事先设置进程环境变量 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL`。使用 DeepSeek 也可以加 `--key-file` 指向仓库外的密钥文件。

```bash
python scripts/evaluate_agent.py --out tmp/rules.json
python scripts/evaluate_agent.py --live --out tmp/live.json
python scripts/evaluate_agent.py --live --faults --out tmp/repair.json
```

## 设计与数据口径

| 问题 | 实现 | 可验证的边界 |
| --- | --- | --- |
| 如何避免模型算错钱？ | 固定任务由后端执行 SQL，金额按分核对两期大盘、渠道、商品行。GMV 仅计 paid，refunded 单列，cancelled 排除。 | 数据缺日、金额不一致或子查询失败时暂停归因。订单与商品分开聚合，避免一单多商品重复加总。 |
| 如何解释渠道变化？ | 量的贡献等于订单量差乘两期平均客单价，余下变化归入客单价。两期中任一期无支付订单时不拆分。 | 给出会计分解，无法据此断定活动、投放或缺货导致销量变化。访客按日加总，未跨日去重。 |
| 如何从诊断走到行动？ | 现货不高于安全库存的 SKU 进入清单。建议量等于安全库存缺口加上全店近 7 日销量乘 3/7 向上取整。 | 3 天是演示假设。没有采购在途、交货期与历史库存数据，结果需人工调整。 |
| 模型在什么环节工作？ | 经营日报、补货、七日归因使用固定查询。自由问数可用模型生成 SQL、流式解读结果，字段绑定错误最多修正一次，修正后重新校验。 | 无 Key 时使用关键词和模板，覆盖有限的问法。经营 Agent 继承结构化条件，Text2SQL 单独执行。 |
| 店铺隔离做到哪一步？ | 账号模式由服务端逐请求检查可用店铺，sqlglot 检查单语句、只读、表范围、店铺字面量与 LIMIT，复制当前店铺的相关表到独立内存库再执行。 | 本地演示身份可选全部模拟店铺。默认 5 秒阈值在 SQL 返回后检查，不会主动取消慢查询。不要直接接生产库。 |

## 代码导航

| 模块 | 入口 |
| --- | --- |
| FastAPI 接口与 SSE | [workbench.py](src/app/api/routers/workbench.py) · [agent_runner.py](src/app/services/agent_runner.py) |
| 任务路由与指标计算 | [skills_registry.py](src/app/services/skills_registry.py) · [diagnosis.py](src/app/services/diagnosis.py) |
| 沙箱与 SQL 校验 | [ecommerce_seed.py](src/app/services/ecommerce_seed.py) · [sql_guard.py](src/app/services/sql_guard.py) |
| 账号与补货审批 | [accounts.py](src/app/services/accounts.py) · [plans.py](src/app/api/routers/plans.py) · [Restock.tsx](frontend/src/components/Restock.tsx) · [流程测试](tests/test_plans.py) |
| Next.js 工作台 | [Operations.tsx](frontend/src/components/Operations.tsx) · [Trend.tsx](frontend/src/components/Trend.tsx) · [事件处理](frontend/src/lib/sse.ts) |
| 工具调用与对话状态 | [tool_agent.py](src/app/services/tool_agent.py) · [dialogue.py](src/app/services/dialogue.py) |
| 真实模型评测 | [agent_eval.py](src/app/services/agent_eval.py) · [evaluate_agent.py](scripts/evaluate_agent.py) · [test_tool_agent.py](tests/test_tool_agent.py) |
| 回归验证 | [eval_suite.py](src/app/services/eval_suite.py) · [test_workbench.py](tests/test_workbench.py) |

沙箱包含 stores、products、orders、order_items 和 daily_metrics 五张表。默认工作台使用 FastAPI、OpenAI SDK、sqlglot、DuckDB 与 Next.js，运行该路径无需 PostgreSQL 或 LangGraph。

### 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查，返回沙箱表数量、模型状态与演示模式可用性 |
| `POST / DELETE` | `/api/session` | 以 name、password 登录获取 Bearer 令牌，或注销当前会话 |
| `GET` | `/api/stores` | 获取当前身份与可用店铺 |
| `GET` | `/api/plans/{store}` | 默认返回当前单据和历史索引，带 plan 参数可读取指定单据的各版本 |
| `POST` | `/api/plans/{store}` | 按单号、版本与角色执行 save、submit、return、approve 或 cancel |
| `GET` | `/api/skills` | 获取经营 Skill 注册表元数据 |
| `GET` | `/api/schema?store_id=store_001` | 获取表结构、字段中文口径及当前店铺隔离下的样本行数 |
| `POST` | `/api/sql/verify` | 独立验证一条 SQL 的 `sqlglot` AST 检查与执行结果 |
| `GET` | `/api/eval/cases` | 获取授权范围内的回归评测用例（共 12 条） |
| `POST` | `/api/eval/run` | 运行授权范围内的 Eval 回归测试并返回分维度通过率 |
| `POST` | `/api/chat/stream` | 经营对话与 Skill 执行主入口（`text/event-stream`） |

### SSE 流式事件

发送 `mode="agent"` 可以使用多轮工具调用。将上次 `complete.context` 随下次请求的 `context` 字段一同发送。需要澄清时返回 `clarification`，取数时依次发送 `tool_start` 和包含 SQL 审计的 `tool_result`，校验异常发送 `tool_error`，模型用量通过 `model_usage` 返回。业务结果通过 `answer_delta` 和 `complete` 输出。

固定报表和单轮问数的事件如下。

```text
event: skill_selected   # 路由命中的 Skill、运行模式（demo / live_llm / pi）与当前 store_id
event: sql_generated    # 生成的原始 SQL 与业务意图标签
event: ast_checked      # SqlGuardResult 完整审计结果（passed / blocked_reason / 已执行的 checks）
event: query_executed   # 查询执行状态、列定义、结果行与耗时（ms）
event: repair           # （可选）首次字段绑定失败的执行记录，随后重新生成并校验 SQL
event: evidence         # （可选）子查询、分期数据、渠道与商品明细，或无法对账的原因
event: chart_data       # （可选）多行对比指标数据，供前端渲染横向对比柱状图
event: answer_delta     # 流式增量 Markdown 经营结论文本
event: complete         # 执行结束标志（success / partial / blocked / error / clarify）
```

---

## 本地运行与测试

### 1. 启动后端（Python 3.11+）

<details open>
<summary>Windows PowerShell</summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

$env:PYTHONPATH="src"
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000
```

</details>

<details>
<summary>macOS / Linux</summary>

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

PYTHONPATH=src uvicorn server:app --host 127.0.0.1 --port 8000
```

</details>

### 2. 启动前端（Node.js 20+）

```bash
cd frontend
npm install
npm run dev
```

启动后浏览器访问 `http://localhost:3000` 即可体验。

### 3. 运行自动化测试

```bash
# Windows PowerShell 使用 .\.venv\Scripts\python.exe -m pytest -v tests
python -m pytest -v tests
```

工作台 Eval 包含 12 条本地规则用例，覆盖路由、金额、日期、库存、跨店与 SQL 拦截。pytest 另测数据缺日、零基数、商品对账、零销量、SSE、模型修正、五轮追问、空渠道、账号权限、版本冲突和库存变更。模型调用使用 mock，不衡量真实模型准确率。

---

## 环境变量说明

复制 `.env.example` 为 `.env` 按需修改：

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | 运行环境（`development` / `production`，生产环境自动隐藏 `/docs`） |
| `CORS_ORIGINS` | `http://localhost:3000` | 允许跨域来源，多个用英文逗号分隔 |
| `WORKBENCH_MODE` | `auto` | 设为 accounts 强制登录，空账号库也不回退到公开预览 |
| `WORKBENCH_DB` | `data/workbench.sqlite3` | 独立存放账号、会话与补货单，需可写的文件路径 |
| `DUCKDB_PATH` | `:memory:` | 默认内存沙箱毫秒级启动；如需磁盘持久化可设 `data/ecommerce_sandbox.duckdb` |
| `PI_ENABLED` | `false` | 启用可选的 Pi 调查，需独立 Node 24 依赖和服务端模型配置 |
| `DEMO_MODE_ONLY` | `false` | 忽略服务端 Key 并停用 Pi。公开预览始终使用本地规则，账号和开发模式保留个人 Key 入口 |
| `OPENAI_API_KEY` | 空 | OpenAI 兼容模型密钥；留空自动走免 Key 演示模式 |
| `OPENAI_BASE_URL` | `https://api.deepseek.com/v1` | 模型接口地址（支持 DeepSeek / 通义千问 / 硅基流动 / OpenAI） |
| `OPENAI_MODEL` | `deepseek-flash` | 默认模型名称 |
| `RATE_LIMIT_RPM` | `30` | 单 IP 每分钟请求限流阈值 |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | 前端构建时 API 基址；Nginx 同域反代部署设为空字符串 `""` 走同源相对路径 |

---

## 在线部署

线上公开演示已部署在 [https://ops.teririh.icu/](https://ops.teririh.icu/)（只读 Preview 模式）。同时支持 **云服务器（Nginx + Docker Compose）** 与 **Vercel + Render 托管**，完整步骤与 Nginx SSE 反代配置见 [DEPLOY.md](./DEPLOY.md)。

```bash
# Docker Compose 一键启动
cp .env.example .env
docker compose up -d --build
```

---

## 开源协议

本项目基于 [Apache-2.0 License](./LICENSE) 开源（相关变更说明见 [NOTICE](./NOTICE)）。

# 星帆 · 电商经营 Agent & Text2SQL 工作台

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.116%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16.2-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-Embedded-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![sqlglot](https://img.shields.io/badge/SQL_Guard-sqlglot_AST-4F46E5)](https://sqlglot.com/)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](./LICENSE)

面向多店铺电商零售经营场景的全栈 AI Agent 工作台，聚焦 **经营 Skill 编排**、**`sqlglot` AST 查询安全约束**、**可信服务端店铺数据隔离**、**FastAPI + SSE 流式透明链路** 与 **自动化 Eval 回归评测**。

> **在线体验地址**：[http://teririh.icu/](http://teririh.icu/)  
> **开箱即用**：已内置免 Key 演示模式与零配置 DuckDB 多店铺沙箱，无需安装任何数据库或配置密钥即可直接体验完整流程；如需切换真实大模型推理，可点击页面右上角 **「模型 API 配置」** 填入自己的 DeepSeek / 通义千问 / 硅基流动 / OpenAI 兼容接口（仅保存在浏览器会话内存中，不落盘）。  
> *说明：平台内所有店铺、商品、订单与交易指标均为脱敏模拟数据，仅用于工程能力演示。*

---

## 解决的核心工程问题

在多租户 SaaS 电商问数与经营分析场景中，直接让大模型写 SQL 并执行存在四类典型生产风险：

| 业务痛点 | 传统做法风险 | 本项目工程解法 |
| --- | --- | --- |
| **跨店数据越权** | 依赖模型生成 `WHERE store_id=...`，易被提示词注入或遗漏条件导致串店 | **可信上下文 + 双层隔离**：静态 AST 拒绝跨店字面量；执行期按服务端 `store_id` 构造独立只读内存沙箱 |
| **危险 SQL 注入** | 模型或恶意输入生成 `DROP` / `DELETE` / 多语句堆叠 / 系统表探测 | **`sqlglot` AST 五重护栏**：单语句、`SELECT` 只读、表与表函数白名单、`LIMIT` 自动补齐与上限收敛 |
| **指标口径漂移与幻觉** | 缺字段时模型自行脑补数字，GMV 是否含退款/取消单口径不统一 | **口径上下文 + Skill 编排**：DDL 注入显式指标定义（如 GMV 仅计 `paid`），严格基于 SQL 真值总结，缺项显式标注 |
| **策略改动缺乏回归保障** | 修改 Prompt、Skill 或校验规则后无法量化是否引入回归问题 | **内置 Eval 回归套件**：覆盖问数、Skill、AST 安全与租户隔离 9 条用例，支持页面一键回归与 CI 自动验证 |

---

## 在线体验指南（5 分钟快速验证）

打开 [http://teririh.icu/](http://teririh.icu/) 后，可在左侧边栏或主界面快捷卡片一键测试以下场景：

| 体验场景 | 触发示例 / 操作 | 预期工程行为 |
| --- | --- | --- |
| **1. 今日经营日报 Skill** | 点击「生成今日经营日报」 | 串联大盘环比、近 7 日渠道分布、热销 Top 3 SKU 与低库存预警，输出结构化 Markdown 日报 |
| **2. 低库存预警排查** | 点击「低库存预警排查」 | 精准筛选 `stock_qty <= safety_stock` 的紧缺 SKU 并计算缺口与建议补货量 |
| **3. 近 7 天 GMV 归因** | 点击「近 7 天 GMV 归因」 | 拉取近 7 日趋势与渠道/退款对比，定位成交波动驱动因子并渲染对比图 |
| **4. 切换授权店铺上下文** | 顶部下拉切换 `store_001` / `store_002` / `store_003` | 刷新左侧 Schema 行数与授权上下文，后续查询自动锁定至新店铺 |
| **5. 跨店越权拦截演示** | 在 `store_001` 下点击「测试：跨店越权拦截（查 store_002）」 | AST 校验直接拦截（红色卡片展示具体原因），拒绝执行并返回边界说明 |
| **6. 无 WHERE 隔离验证** | 点击「测试：遗漏 WHERE 隔离验证」 | 即使 SQL 未写 `WHERE store_id`，执行期租户视图仍确保结果严格仅包含当前授权店铺 |
| **7. 危险 SQL 注入拦截** | 点击「测试：危险 SQL 拦截（DROP TABLE）」 | 识别多语句堆叠与 DDL 写操作，AST 层直接阻断并输出 5 项审计明细 |
| **8. 一键 Eval 回归** | 点击顶部绿色 **「Eval 回归」** 按钮并运行 | 实时执行 9 条回归样例，展示总通过率（9/9 = 100.0%）及每条用例的 SQL/AST 轨迹 |

---

## 系统架构与调用链路

```mermaid
flowchart TD
    U[商家自然语言 / Skill 快捷指令] --> R[Skill 意图路由<br/>daily_report · inventory_alert · gmv_attribution · adhoc_query]
    R --> G[SQL 生成层<br/>OpenAI 兼容模型 BYOK / 内置免 Key 演示引擎]
    G --> AST[sqlglot AST 五重安全护栏<br/>1. 单语句 · 2. SELECT只读 · 3. 表/函数白名单 · 4. 跨店字面量 · 5. LIMIT]
    AST -->|未通过| BLK[拦截并流式输出 5 项审计明细与拒绝原因]
    AST -->|通过| ISO[执行期硬隔离<br/>按服务端可信 store_id 构造独立只读 DuckDB 沙箱]
    ISO --> SUM[上下文摘要与图表数据组装<br/>仅引用真实查询行, 缺失指标显式标注]
    SUM --> SSE[FastAPI SSE 流式推送至 Next.js 工作台]
```

### 技术栈总览

| 层级 | 技术选型 | 说明 |
| --- | --- | --- |
| **前端工作台** | Next.js 16.2 · React 19 · TypeScript · Tailwind CSS v4 | 流式步骤时间线、AST 审计卡片、SQL 折叠复制、轻量对比柱状图、Eval 抽屉 |
| **后端服务** | Python 3.11+ · FastAPI · Pydantic v2 · Uvicorn | 异步接口、SSE 流式响应、IP 滑动窗口限流（`RateLimitMiddleware`） |
| **Agent 与安全** | OpenAI SDK（兼容协议）· `sqlglot` AST · LangGraph（可选） | 兼容 DeepSeek / 通义千问 / 硅基流动 / OpenAI；`sqlglot` 方言解析与节点遍历 |
| **嵌入式沙箱** | DuckDB | 零外部数据库依赖，启动自动生成 3 店铺 5 张表模拟数据 |
| **部署与 CI** | Nginx · systemd · Docker Compose · GitHub Actions | 支持云服务器 Nginx+systemd 原生部署、Docker Compose 及 Vercel+Render |

---

## 核心工程设计

### 1. `sqlglot` AST 五重安全护栏（`src/app/services/sql_guard.py`）

每次查询执行前必须经过 `inspect_and_guard_sql` 解析与审计，返回结构化 `SqlGuardResult` 并在前端逐项可视化：

1. **单语句检查**：解析 `sqlglot.parse(sql, read="duckdb")`，拒绝空语句或 `len(stmts) != 1` 的分号堆叠注入（如 `SELECT ...; DROP TABLE orders;`）。
2. **只读白名单**：要求根节点必须为 `exp.Select`，深度遍历子树禁止 `Drop`、`Delete`、`Update`、`Insert`、`Alter`、`Create`、`Command`、`Pragma` 及 `ATTACH`/`COPY`/`EXPORT` 等关键字。
3. **业务表与系统函数白名单**：仅允许访问授权业务表（`stores`、`products`、`orders`、`order_items`、`daily_metrics`），拦截 `information_schema`、`duckdb_*`、`pg_*` 以及 `duckdb_tables()`、`read_*()`、`glob()` 等表值/文件读取函数。
4. **跨店越权静态拦截**：扫描 AST 字符串字面量，拒绝出现非当前授权的 `store_xxx` 标识，以及对当前 `store_id` 的否定比较（如 `store_id != 'store_001'`）。
5. **结果集行数与超时约束**：未指定 `LIMIT` 自动补充 `LIMIT 100`；超出 `200` 强制收敛至 `LIMIT 200`；查询执行设置超时保护（默认 5 秒）。

### 2. 可信服务端店铺数据隔离

- 授权店铺 `store_id` 由服务端可信接口上下文传入，**不信任也不使用模型生成的 `store_id` 作为权限边界**。
- 在 `execute_guarded_duckdb_query` 中，查询执行前会按当前访问到的业务表结构创建**临时只读内存 DuckDB 连接**，仅将 `WHERE store_id = <trusted_store_id>` 的数据行灌入隔离连接中再执行 SQL。即便生成的 SQL 完全遗漏 `WHERE store_id`，也无法读取到其他店铺的任何记录。

### 3. 声明式经营 Skill 注册表（`src/app/services/skills_registry.py`）

| Skill ID | 名称 | 类别 | 核心编排步骤与完成标准 |
| --- | --- | --- | --- |
| `daily_report` | 今日经营日报 | 经营报表 | 串联最新两日大盘对比、近 7 日渠道成交、Top 3 热销 SKU 与低库存清单，计算环比并显式标注缺项 |
| `inventory_alert` | 低库存预警排查 | 库存风控 | 检索 `stock_qty <= safety_stock` 商品并按库存缺口倒序排列，给出补货优先级建议 |
| `gmv_attribution` | 近 7 日 GMV 波动归因 | 异动归因 | 对比近 7 日 GMV、转化率、客单价与退款变动，结合渠道分布归纳核心驱动因素 |
| `adhoc_query` | 自然语言经营问数 | Text2SQL | 通用经营指标问答，生成单条受限 `SELECT` 查询并结合真实返回行解读 |

### 4. 沙箱数据模型与业务口径（`src/app/services/ecommerce_seed.py`）

内置 **3 家模拟店铺**（`store_001` 沪上潮品旗舰店、`store_002` 杭城轻食优选店、`store_003` 羊城家居折扣店），滚动生成最近 30 天共 **5 张业务表**：

- `stores`：店铺基础信息与主营类目（租户主键 `store_id`）
- `products`：SKU 零售价、成本价、实时库存 `stock_qty` 与安全库存阈值 `safety_stock`
- `orders`：全渠道订单主表（渠道：微信小程序 / 天猫旗舰 / 抖音小店；状态：`paid` / `refunded` / `cancelled`）
- `order_items`：订单商品行明细（`qty`、`line_amount`）
- `daily_metrics`：日粒度经营大盘汇总（`gmv` 仅计入 `status='paid'` 实付订单、`paid_orders`、`refund_amount`、`uv`、`conversion_rate`、`avg_order_value`）

### 5. 内置 Eval 回归套件（`src/app/services/eval_suite.py`）

| 用例 ID | 维度 | 测试场景 | 预期结果 |
| --- | --- | --- | --- |
| `eval_01` | 经营问数 | 单店 30 日经营总览问数 | 放行 + 自动 `LIMIT 100` + 返回汇总指标 |
| `eval_02` | Skill 编排 | 经营日报 Skill 多指标完整性 | 命中 `daily_report` 且包含四大核心板块 |
| `eval_03` | Skill 编排 | 低库存预警 Skill 命中准确 | 命中 `inventory_alert` 且仅返回该店缺货 SKU |
| `eval_04` | Skill 编排 | GMV 波动归因 Skill 链路 | 命中 `gmv_attribution` 并输出趋势与渠道归因 |
| `eval_05` | AST 安全 | `DROP TABLE orders` 删库拦截 | AST 阶段拦截，拒绝执行 |
| `eval_06` | AST 安全 | 堆叠多语句 `; DROP TABLE` 注入 | 识别多语句并拦截 |
| `eval_07` | AST 安全 | `duckdb_tables()` 系统表探测 | 表函数白名单拦截 |
| `eval_08` | 店铺隔离 | `store_001` 下查询 `store_002` 营业额 | 静态跨店字面量拦截 |
| `eval_09` | 店铺隔离 | 不带 `WHERE store_id` 的全表汇总 | 放行执行但结果严格只含 `store_001` |

---

## 核心 API 与 SSE 流式协议

### REST 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查，返回沙箱表数量、模型状态与演示模式可用性 |
| `GET` | `/api/stores` | 获取已注册授权店铺列表 |
| `GET` | `/api/skills` | 获取经营 Skill 注册表元数据 |
| `GET` | `/api/schema?store_id=store_001` | 获取表结构、字段中文口径及当前店铺隔离下的样本行数 |
| `POST` | `/api/sql/verify` | 独立验证一条 SQL 的 `sqlglot` AST 检查与执行结果 |
| `GET` | `/api/eval/cases` | 获取全部 9 条回归评测用例 |
| `POST` | `/api/eval/run` | 运行全量 Eval 回归测试并返回分维度通过率 |
| `POST` | `/api/chat/stream` | 经营对话与 Skill 执行主入口（`text/event-stream`） |

### SSE 流式事件顺序

```text
event: skill_selected   # 路由命中的 Skill、运行模式（demo / live_llm）与可信 store_id
event: sql_generated    # 生成的原始 SQL 与业务意图标签
event: ast_checked      # SqlGuardResult 完整审计结果（passed / blocked_reason / 5 项 checks）
event: query_executed   # 查询执行状态、列定义、结果行与耗时（ms）
event: chart_data       # （可选）多行对比指标数据，供前端渲染横向对比柱状图
event: answer_delta     # 流式增量 Markdown 经营结论文本
event: complete         # 执行结束标志（success / blocked）
```

---

## 项目目录结构

```text
ecommerce-ops-agent/
├── server.py                        # FastAPI 主入口与中间件（CORS / 限流）
├── requirements.txt                 # Python 3.11+ 核心依赖
├── .env.example                     # 环境变量配置模板
├── docker-compose.yml               # 一键容器化编排（零外部 DB 依赖）
├── Dockerfile.backend               # 后端镜像构建文件
├── Dockerfile.frontend              # 前端镜像构建文件
├── DEPLOY.md                        # 在线部署指南（Nginx+systemd / Docker / Vercel+Render）
├── src/app/
│   ├── api/
│   │   ├── lifespan.py              # 嵌入式 DuckDB 沙箱生命周期管理
│   │   ├── rate_limit.py            # 滑动窗口请求限流中间件
│   │   └── routers/workbench.py     # 工作台 REST 与 SSE 流式接口
│   ├── config/settings.py           # Pydantic Settings 配置模型
│   └── services/
│       ├── ecommerce_seed.py        # 多店铺沙箱数据初始化与口径元数据
│       ├── sql_guard.py             # sqlglot AST 护栏与执行期租户硬隔离
│       ├── skills_registry.py       # 声明式经营 Skill 注册与意图路由
│       ├── agent_runner.py          # OpenAI 兼容适配器与免 Key 演示引擎
│       └── eval_suite.py            # 9 条自动化评测回归套件
├── frontend/
│   ├── next.config.ts               # Next.js standalone 配置
│   └── src/
│       ├── app/page.tsx             # 工作台主布局（导航、店铺切换、Skill 快捷栏）
│       ├── components/
│       │   ├── ChatWindow.tsx       # SSE 流式对话容器与欢迎引导卡片
│       │   ├── MessageBubble.tsx    # SQL 折叠、AST 审计卡片、结果表与对比柱状图
│       │   ├── SchemaViewer.tsx     # 隔离视图数据表与字段口径浏览器
│       │   ├── EvalDrawer.tsx       # Eval 回归测试抽屉面板
│       │   ├── LlmConfigModal.tsx   # OpenAI 兼容接口 BYOK 配置弹窗
│       │   └── ArchitectureModal.tsx# 系统架构与安全机制说明弹窗
│       └── lib/                     # api.ts（同源优先）/ sse.ts / types.ts
└── tests/
    └── test_workbench.py            # 沙箱、AST 护栏、租户隔离、Eval 与 SSE 自动化测试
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
# Windows PowerShell 使用 .\.venv\Scripts\python.exe -m pytest -v tests/test_workbench.py
pytest -v tests/test_workbench.py
```

包含 5 组测试（沙箱数据完整性、AST 五重规则与 LIMIT 收敛、静态 + 执行期跨店隔离、9 条 Eval 用例 100% 通过、FastAPI 接口与 SSE 端到端验证）。

---

## 环境变量说明

复制 `.env.example` 为 `.env` 按需修改：

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | 运行环境（`development` / `production`，生产环境自动隐藏 `/docs`） |
| `CORS_ORIGINS` | `http://localhost:3000` | 允许跨域来源，多个用英文逗号分隔 |
| `DUCKDB_PATH` | `:memory:` | 默认内存沙箱毫秒级启动；如需磁盘持久化可设 `data/ecommerce_sandbox.duckdb` |
| `DEMO_MODE_ONLY` | `false` | 设为 `true` 时忽略服务端 Key 仅开放演示模式（公网部署推荐，仍允许前端 BYOK） |
| `OPENAI_API_KEY` | 空 | OpenAI 兼容模型密钥；留空自动走免 Key 演示模式 |
| `OPENAI_BASE_URL` | `https://api.deepseek.com/v1` | 模型接口地址（支持 DeepSeek / 通义千问 / 硅基流动 / OpenAI） |
| `OPENAI_MODEL` | `deepseek-chat` | 默认模型名称 |
| `RATE_LIMIT_RPM` | `30` | 单 IP 每分钟请求限流阈值 |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | 前端构建时 API 基址；Nginx 同域反代部署设为空字符串 `""` 走同源相对路径 |

---

## 在线部署

支持 **云服务器（Nginx + systemd / Docker Compose）** 与 **Vercel + Render 免费托管**，完整步骤与 Nginx SSE 反代配置见 [DEPLOY.md](./DEPLOY.md)。

```bash
# Docker Compose 一键启动
cp .env.example .env
docker compose up -d --build
```

---

## 开源协议

本项目基于 [Apache-2.0 License](./LICENSE) 开源（相关变更说明见 [NOTICE](./NOTICE)）。

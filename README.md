# 星帆 · 电商经营 Agent & Text2SQL 工作台

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.116%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16.2-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-Embedded-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![sqlglot](https://img.shields.io/badge/SQL_Guard-sqlglot_AST-4F46E5)](https://sqlglot.com/)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](./LICENSE)

**一家店本周多卖了 3,517 元，增长来自哪里？哪些商品需要补货？**

星帆用三家模拟店铺的订单、商品与库存做经营复盘。先看渠道增减额，进入商品明细，再把低库存商品整理成可复核的补货草稿。每一步都能展开查看 SQL、校验记录和数据行。无需 API Key 即可运行，接入 OpenAI 兼容接口后可做自由问数。

![经营概览，按渠道拆分 GMV 变化并查看商品明细](docs/overview.png)

> 截图取自 2026-12-13 的本地模拟数据，日期与金额随沙箱初始化变化。[原在线演示](http://teririh.icu/) 的版本可能滞后。仅在本地或可信 HTTPS 环境配置自己的密钥。

## 两分钟走完一次经营复盘

1. 打开 **经营概览**，切换成交额、支付订单、退款金额和访客人次。实线与虚线分别是最新 7 天和前 7 天，同一位置对应相同星期。
2. 在 **渠道贡献** 中选择抖音小店。截图中的微信小程序成交额最高，却减少了 3,859 元。抖音增加 6,248 元，天猫增加 1,128 元，三者合计正好增加 3,517 元。
3. 点击 **追问量价变化**，比较订单量与客单价的贡献。回到概览，勾选 **仅看低库存**，点击某行的 **复核补货**。
4. 对照全店销量、现货与安全库存调整数量。填 0 可排除一行，**导出补货草稿** 下载 CSV。切换店铺或刷新会清空草稿，不会提交采购。**经营日报** 可下载 Markdown。
5. 在 **智能问数** 试问“昨天的 GMV 和订单数是多少？”或“最近 30 天各渠道成交占比”。在 **数据与验证** 查看表结构、验证查询边界或运行 Eval。

![按可售天数排序，复核补货量并导出 CSV](docs/stock.png)

## 设计与数据口径

| 问题 | 实现 | 可验证的边界 |
| --- | --- | --- |
| 如何避免模型算错钱？ | 固定任务由后端执行 SQL，金额按分核对两期大盘、渠道、商品行。GMV 仅计 paid，refunded 单列，cancelled 排除。 | 数据缺日、金额不一致或子查询失败时暂停归因。订单与商品分开聚合，避免一单多商品重复加总。 |
| 如何解释渠道变化？ | 量的贡献等于订单量差乘两期平均客单价，余下变化归入客单价。两期中任一期无支付订单时不拆分。 | 给出会计分解，无法据此断定活动、投放或缺货导致销量变化。访客按日加总，未跨日去重。 |
| 如何从诊断走到行动？ | 现货不高于安全库存的 SKU 进入清单。建议量等于安全库存缺口加上全店近 7 日销量乘 3/7 向上取整。 | 3 天是演示假设。没有采购在途、交货期与历史库存数据，结果需人工调整。 |
| 模型在什么环节工作？ | 经营日报、补货、七日归因使用固定查询。自由问数可用模型生成 SQL、流式解读结果，字段绑定错误最多修正一次，修正后重新校验。 | 无 Key 时使用关键词和模板，覆盖有限的问法。问数逐次独立，渠道追问显式携带渠道名，不依赖会话记忆。 |
| 店铺隔离做到哪一步？ | 服务端检查所选店铺是否在样例列表中，sqlglot 检查单语句、只读、表范围、店铺字面量与 LIMIT，复制当前店铺的相关表到独立内存库再执行。 | 三个模拟店铺均可选，未接入用户身份鉴权。默认 5 秒阈值在 SQL 返回后检查，不会主动取消慢查询。不要直接接生产库。 |

## 代码导航

| 模块 | 入口 |
| --- | --- |
| FastAPI 接口与 SSE | [workbench.py](src/app/api/routers/workbench.py) · [agent_runner.py](src/app/services/agent_runner.py) |
| 任务路由与指标计算 | [skills_registry.py](src/app/services/skills_registry.py) · [diagnosis.py](src/app/services/diagnosis.py) |
| 沙箱与 SQL 校验 | [ecommerce_seed.py](src/app/services/ecommerce_seed.py) · [sql_guard.py](src/app/services/sql_guard.py) |
| Next.js 工作台 | [Operations.tsx](frontend/src/components/Operations.tsx) · [Trend.tsx](frontend/src/components/Trend.tsx) · [事件处理](frontend/src/lib/sse.ts) |
| 回归验证 | [eval_suite.py](src/app/services/eval_suite.py) · [test_workbench.py](tests/test_workbench.py) |

沙箱包含 stores、products、orders、order_items 和 daily_metrics 五张表。默认工作台使用 FastAPI、OpenAI SDK、sqlglot、DuckDB 与 Next.js，运行该路径无需 PostgreSQL 或 LangGraph。

### 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/api/health` | 健康检查，返回沙箱表数量、模型状态与演示模式可用性 |
| `GET` | `/api/stores` | 获取模拟店铺列表 |
| `GET` | `/api/skills` | 获取经营 Skill 注册表元数据 |
| `GET` | `/api/schema?store_id=store_001` | 获取表结构、字段中文口径及当前店铺隔离下的样本行数 |
| `POST` | `/api/sql/verify` | 独立验证一条 SQL 的 `sqlglot` AST 检查与执行结果 |
| `GET` | `/api/eval/cases` | 获取全部 12 条回归评测用例 |
| `POST` | `/api/eval/run` | 运行全量 Eval 回归测试并返回分维度通过率 |
| `POST` | `/api/chat/stream` | 经营对话与 Skill 执行主入口（`text/event-stream`） |

### SSE 流式事件顺序

```text
event: skill_selected   # 路由命中的 Skill、运行模式（demo / live_llm）与当前 store_id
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
# Windows PowerShell 使用 .\.venv\Scripts\python.exe -m pytest -v tests/test_workbench.py
python -m pytest -v tests/test_workbench.py
```

工作台 Eval 包含 12 条本地规则用例，覆盖路由、金额、日期、库存、跨店与 SQL 拦截。pytest 另测数据缺日、零基数、商品对账、零销量、SSE 和模型修正分支。模型调用使用 mock，不衡量真实模型准确率。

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

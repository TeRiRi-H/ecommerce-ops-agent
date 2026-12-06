# 星帆 · 电商经营 Agent & Text2SQL 工作台

面向电商零售多店铺经营场景的全栈 AI Agent 展示项目，聚焦 **经营 Skill 编排**、**`sqlglot` AST 查询安全约束**、**可信服务端店铺数据隔离**、**SSE 流式工作台** 与 **自动化 Eval 回归评测**。

> 项目内置的全部店铺、商品、订单与指标数据均为脱敏模拟生成。

---

## 核心工程亮点

1. **零配置多店铺电商沙箱（DuckDB）**
   - 启动时自动初始化 `stores`、`products`、`orders`、`order_items`、`daily_metrics` 五张表（3 家模拟店铺、近 30 天交易与日经营大盘），附完整中文字段释义与指标口径。
2. **可信服务端店铺数据隔离**
   - 店铺上下文（`store_id`）由服务端可信接口传递，不以模型生成的参数替代授权。
   - **静态拦截**：`sqlglot` AST 拒绝跨店 `store_id` 字面量与否定条件；
   - **执行期硬隔离**：查询前在隔离内存连接中按可信 `store_id` 构造只读租户视图，即使 SQL 遗漏 `WHERE store_id` 也绝不泄漏跨店数据。
3. **`sqlglot` AST 五重安全护栏**
   - 单语句检查（拦截堆叠多语句注入）、只读白名单（拦截 `DROP`/`DELETE`/`UPDATE`/`INSERT` 等）、业务表与表函数白名单（拦截 `duckdb_tables()` / `information_schema`）、租户隔离校验、自动补充/收敛 `LIMIT`（默认 100，上限 200）。
4. **经营 Skill 注册表与上下文工程**
   - 内置「今日经营日报」「低库存预警排查」「近 7 日 GMV 波动归因」「自然语言经营问数」四大 Skill，日报自动串联大盘环比、渠道占比、Top 3 SKU 与缺货清单，缺失指标显式标注不编造。
5. **OpenAI 兼容接口 + 免 Key 演示模式**
   - 支持 DeepSeek / 通义千问 / 硅基流动 / OpenAI（支持后端 `.env` 与前端会话级 BYOK）；未配置 Key 时自动运行内置演示引擎，依然完整走通 **SQL 生成 → AST 校验 → DuckDB 真实执行 → 经营结论** 全链路。
6. **内置 Eval 回归评测面板**
   - 内置 9 条测试用例（正常问数、日报 Skill、库存 Skill、GMV 归因、DDL/多语句/系统表拦截、跨店越权拦截、无 `WHERE` 隔离），一键运行并输出分维度通过率。

---

## 系统调用链路

```mermaid
flowchart TD
    U[商家自然语言 / Skill 快捷指令] --> R[Skill 意图路由]
    R --> G[SQL 生成: OpenAI 兼容模型 / 免 Key 演示引擎]
    G --> AST[sqlglot AST 校验: 单语句 / SELECT只读 / 表白名单 / 跨店字面量 / LIMIT]
    AST -->|拦截| BLK[返回拦截原因与 5 项审计明细]
    AST -->|放行| ISO[按服务端可信 store_id 构造只读隔离 DuckDB 视图执行]
    ISO --> SUM[基于真实结果生成带口径的 Markdown 摘要与对比图]
    SUM --> SSE[FastAPI SSE 流式输出至 Next.js 工作台]
```

---

## 目录索引（核心改造模块）

- `src/app/services/ecommerce_seed.py`：多店铺 DuckDB 脱敏沙箱自动初始化与口径元数据
- `src/app/services/sql_guard.py`：`sqlglot` AST 安全检查引擎与执行期租户硬隔离
- `src/app/services/skills_registry.py`：声明式经营 Skill 注册表与路由匹配
- `src/app/services/agent_runner.py`：OpenAI 兼容适配器、免 Key 演示引擎与 SSE 流式编排
- `src/app/services/eval_suite.py`：9 条自动化评测与回归套件
- `src/app/api/routers/workbench.py`：工作台 REST + SSE 路由（`/api/health`、`/api/stores`、`/api/schema`、`/api/chat/stream`、`/api/eval/run`）
- `frontend/src/app/page.tsx`：中文电商经营 Agent 工作台主界面
- `tests/test_workbench.py`：核心自动化单测

---

## 本地启动

### 1. 启动后端（Python 3.11+）

```powershell
# 创建并激活虚拟环境后安装依赖（见 requirements.txt）
$env:PYTHONPATH="src"
uvicorn server:app --host 127.0.0.1 --port 8000
```

### 2. 启动前端（Node.js 20+）

```powershell
cd frontend
npm install
npm run dev
```

浏览器访问 `http://localhost:3000` 即可直接体验；点击右上角 **Eval 回归** 可一键运行 9 条回归评测。

---

## 在线部署

详细步骤见 [DEPLOY.md](./DEPLOY.md)（支持 **Vercel + Render** 免费托管与 **Docker Compose + Nginx** 一键部署）。

# 星帆最终验证与交付记录

[中文说明](../README.md) · [英文入口](../README.en.md) · [任务清单](../.sdd/xingfan-agent/tasks.md) · [v1.6 交付报告](v1.6.md) · [v2.3 交付说明](v2.3.md)

- **验证日期**：2026-12-25
- **代码基线**：`a61d208`（`main`，已清理本地旧未提交文件与 4 个历史草稿文件后复跑）
- **线上演示地址**：[https://ops.teririh.icu/](https://ops.teririh.icu/)（v2.3 只读 Preview 模式）

## 1. 本机干净基线验证结果（2026-12-25）

| 检查项 | 命令 / 范围 | 实际结果 | 备注 |
| --- | --- | --- | --- |
| 后端全量测试 | `.\.venv\Scripts\python.exe -m pytest -q tests` | `94 passed, 26 skipped`（`363.79s`，exit `0`） | 跳过项依赖外部 `TEST_FULL_DSN` / `TEST_REDIS_URL` / `TEST_KNOWLEDGE` |
| Pi Runtime 类型检查 | `npm --prefix pi-runtime run typecheck` | exit `0` | `tsc --noEmit --strict` 校验 `src/loop.ts` |
| Pi SDK 协议与受控循环 | `.\.venv\Scripts\python.exe -m pytest -q tests/test_pi_loop.py` | `8 passed, 1 skipped`（`38.38s`，exit `0`） | 本机 Node `v24.20.0` |
| Demo 幂等初始化（连跑 2 次） | `scripts/initialize_sandbox.py --mode demo --db tmp/final-demo.sqlite3 --duckdb tmp/final-demo.duckdb` | 两次均为 exit `0`，表行数完全一致 | `daily_metrics=90`, `order_items=3494`, `orders=2648`, `products=18`, `stores=3`；SQLite `accounts=0`, `sessions=0`, `plan_events=0` |
| 核心基线复现（连跑 2 次） | `scripts/evaluate_agent.py --out tmp/final-rules-1.json` / `tmp/final-rules-2.json` | 两次均 `14/14` + 澄清 `2/2`，`model_calls=0`，逐题业务结果完全一致（`CORE_REPRO_OK`） | Run 1 `p50=622ms / p95=2412ms`；Run 2 `p50=621ms / p95=2432ms` |
| `Xingfan-Eval 150` 免 Key 基准 | `scripts/evaluate_agent.py --suite xingfan --out tmp/final-xingfan-150.json` | `150/150`（`first_pass=150`, `final_pass=150`, `missing_count=0`, `model_calls=0`, `tokens=0`, `cost_micro=0`） | `manifest_valid=True`，`p50=0ms / p95=1655ms`，`SHA256=982de5d0b9234979cb0649192dbcbf875e0e7576843cb3cfd628141a99f45002` |
| 前端 Lint | `npm --prefix frontend run lint` | exit `0` | ESLint 零错误 |
| 前端类型检查 | `cd frontend && npx tsc --noEmit` | exit `0` | TypeScript 零错误 |
| 前端生产构建 | `npm --prefix frontend run build` | exit `0` | Next.js `16.2.0` (`--webpack`) 静态预渲染成功 |
| 浏览器 E2E（4 份 spec） | `PW_CHANNEL=chrome npx playwright test tests/workbench.spec.ts tests/delivery.spec.ts tests/knowledge.spec.ts tests/platform.spec.ts` | `8 passed, 1 skipped`（`1.4m`，exit `0`） | 跳过 `delivery.spec.ts:69`（需 `XINGFAN_DELIVERY` Full PG 环境） |

### `Xingfan-Eval 150` 分类明细（免 Key 本地规则）

快照：`2026-12-13` · 清单：[evals/xingfan/manifest.json](../evals/xingfan/manifest.json)

| 类别 | 计划数 | 实跑数 | 通过数 |
| --- | ---: | ---: | ---: |
| 基础经营问数 | 25 | 25 | 25 |
| 多轮上下文 | 15 | 15 | 15 |
| Text2SQL 业务口径 | 20 | 20 | 20 |
| 多工具协作 | 15 | 15 | 15 |
| 多 Agent 复杂任务 | 10 | 10 | 10 |
| RAG 与记忆 | 10 | 10 | 10 |
| ERP 与库存补货 | 15 | 15 | 15 |
| 权限与安全 | 15 | 15 | 15 |
| 异常恢复与审批 | 10 | 10 | 10 |
| RSI 回归验证 | 15 | 15 | 15 |
| **合计** | **150** | **150** | **150** |

## 2. GitHub Actions CI 记录（真实中间件集成）

- **Workflow Run**：`51766540499`（提交 `a61d208`，分支 `main`，状态：**success**）
- **`frontend-build`**：通过（`1m5s`）
- **`backend-tests`**（连接真实 `pgvector/pgvector:pg16`、`redis:7`、`rabbitmq:4-alpine` 与 SHA256 校验构建的 MinIO）：通过（`8m4s`）
  - 全量 `pytest`：`112 passed, 8 skipped`（`328.05s`）
  - 幂等初始化与核心基线连跑 2 次：`14/14` + `2/2` 澄清，`model_calls=0`
  - `Xingfan-Eval 150`：`150/150`，`model_calls=0`，`p50=0ms / p95=765ms`
  - Pi SDK（Node 24 + `test_pi_loop.py`）：`9 passed`（`38.18s`）
- **`live-model-eval`**：未触发（仅在 `workflow_dispatch` 且显式勾选并配置密钥时运行，常规 push/PR 不消耗额度）

## 3. 线上站点实测核对（2026-12-25）

- **入口协议**：`http://ops.teririh.icu/` 自动跳转至 `https://ops.teririh.icu/`（HTTP `200`）。
- **导航与视角**：顶栏含店铺切换、三视角切换（`全部视角 / 访客演示 / 运营工作台 / 开发者中心`）与 `只读预览` 徽标；侧栏包含全部 12 个功能视图及 `Eval 回归` 入口。
- **核心路由实测（均 HTTP `200`）**：
  - `/?view=demo`：展示 6 个只读场景（v1.6 四场景 + v1.8 场景 A/B）。
  - `/?view=crm`：展示 `store_001` 360° 客户档案、RFM 与模拟代次。
  - `/?view=workflows`：渲染 React Flow 可视化画布（`daily_report_v1`，7 个节点，试跑实例 `wfr-4d9af84dba`）。
  - `/?view=developer`：展示 9 项逻辑服务拓扑、白名单 MCP Inspector 与隔离故障实验室。
  - `Eval 回归` 抽屉包含 4 个页签：`本地规则回归`（12 条）、`DeepSeek 实测报告`、`Xingfan-Eval 150 基准`（`SHA256 982de5d0b923`）与 `RSI 策略对比`。
- **后端接口实测（均 HTTP `200`）**：
  - `/api/health`：`demo_mode_available=true`、`server_llm_configured=false`、`pi_enabled=false`、`sandbox_tables=5`。
  - `/api/advanced/status`：`prometheus_enabled=false`、`loki_enabled=false`、`langfuse_enabled=false`、`elasticsearch_required=false`。
  - `/api/demo/scenarios?store_id=store_001`：`paid_calls=0`、`shared_writes=0`，包含 `v1.6` 四场景与 `v1.8` A/B 共 6 个场景。
- **已知域名说明**：根域名 `http://teririh.icu/` 当前返回 Nginx `404`（HTTPS 证书不可信），全部文档已统一更新至 `https://ops.teririh.icu/`。

## 4. 评测口径分离统计

| 实验类型 | 数据来源 | 覆盖规模 | 实测结果 | 费用与模型调用 |
| --- | --- | --- | --- | --- |
| `Xingfan-Eval 150` 本地规则 | 本机 `tmp/final-xingfan-150.json` 与 CI `51766540499` | 150 / 150 | `150/150`（`first_pass` & `final_pass`） | `model_calls=0`，`cost_micro=0` |
| 核心基线本地规则 | 本机 `tmp/final-rules-{1,2}.json` | 14 取数 + 2 澄清 | `14/14` + `2/2`（两次一致） | `model_calls=0` |
| 历史 DeepSeek Flash 实模报告 | [frontend/src/lib/eval-report.json](../frontend/src/lib/eval-report.json)（快照 `2026-12-13`） | 14 取数 + 2 澄清 + 3 故障注入 | 常规 `14/14`、澄清 `2/2`、注入修正 `3/3` | `28 + 9` 次请求，`39,994 + 12,175` tokens（P95 `3,071ms`） |
| `Xingfan-Eval 150` 真实付费模型 | 未执行 | 0 / 150 | 待按需触发 | 本机及 GitHub Secrets 均未配置 `OPENAI_API_KEY` |

## 5. 展示范围与未执行的人工项

- **持久化范围**：v1.0–v1.3 与 v1.6 已接入 PostgreSQL（`full.MIGRATIONS` rev 1–10）并在 CI 验证真实中间件；v1.4–v1.5 与 v1.7–v2.3 扩展展示模块（`src/app/modules/*`）采用隔离内存态账本，重启进程后回到种子状态，满足 Demo 展示用途。
- **本机 Docker Compose 重启演练**：本机 Docker Desktop 守护进程未启动，未在宿主机重复执行 `docker compose --profile full restart worker`；Full 迁移、权限、回执恢复、死信与降级由自动化测试及 GitHub Actions `51766540499` 覆盖。
- **演示录屏**：可选人工项，尚未补录。
- **正式自动送审与 v3.0**：Q1 税费/运费正式口径尚未书面确认，正式自动送审及 v3.0 长期 Mission / 外部 A2A 自主委托维持关闭。
- **提交状态**：本轮文档同步与验证记录尚未提交并推送到 GitHub（当前工作区基线为 `a61d208`）。

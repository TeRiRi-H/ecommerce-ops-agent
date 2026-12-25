# 部署、初始化与复现指南（星帆 · 电商经营 Agent）

[在线演示](https://ops.teririh.icu/) · [英文入口](README.en.md) · [v1.6 交付报告](docs/v1.6.md) · [最终验证记录](docs/final-verification.md) · [架构与时序](docs/architecture.md) · [API 参考](docs/api.md)

项目按 **Demo / Full / Advanced / Benchmark** 四种隔离路径组织，避免相互串库或误触付费模型调用。

---

## 方式一：Demo Profile（默认零依赖公开演示）

```bash
cp .env.example .env
docker compose up -d --build
# 或显式指定 profile:
docker compose --profile demo up -d --build
```

- 默认仅启动 `backend`（`8000`，强制 `DEMO_MODE_ONLY=true`、`FULL_DSN=""`、`OPENAI_API_KEY=""`）与 `frontend`（`3000`），使用独立卷 `demo_sandbox_data`。默认绑定 `127.0.0.1`，便于配合宿主机 Nginx 反代。
- 健康检查：`curl http://127.0.0.1:8000/api/health`。
- 公开四场景直达：`http://127.0.0.1:3000/?view=demo`（免登录、免 Key、零共享写入、零付费调用）。

### 云服务器 + Nginx 同域反代（推荐灰度切换）

在 `.env` 中配置：

```env
ENVIRONMENT=production
NEXT_PUBLIC_API_URL=
CORS_ORIGINS=http://your-domain.com,https://your-domain.com
RATE_LIMIT_RPM=60
# 如需与旧服务并行试跑，可先使用临时端口验证后再切 Nginx：
# DEMO_BIND_HOST=127.0.0.1
# DEMO_BACKEND_PORT=18000
# DEMO_FRONTEND_PORT=13000
```

> 说明：`NEXT_PUBLIC_API_URL=` 留空（不是省略）时，`docker-compose.yml` 会将其原样传入前端构建，生成同域相对路径 `/api/...`，避免跨域问题。请**不要**使用仓库中遗留的 `docker-compose.prod.yml`（旧上游 Text2SQL 模板）部署星帆。

---

## 方式二：Full Profile（完整中间件 + Worker + RSI）

Full Profile 启动 `postgres`（`pgvector/pgvector:pg16`）、`redis`（`redis:7`）、`rabbit`（`rabbitmq:4-alpine`）、`minio`（由 `Dockerfile.minio` 校验官方源码构建）、`backend-full`（`8001`）、`worker`、`knowledge-search`、`knowledge-maintenance`、`frontend-full`（`3001`），全部使用独立卷 `full_pgdata`、`full_minio`、`full_sandbox_data` 与 `127.0.0.1` 监听端口。

```bash
docker compose --profile full up -d --build
docker compose --profile full ps
```

### 可重复初始化（幂等，不清空历史数据）

```bash
# Demo 初始化（连续运行两次保留已有账号和补货单）
PYTHONPATH=src python scripts/initialize_sandbox.py --mode demo --db data/workbench.sqlite3 --duckdb data/ecommerce_sandbox.duckdb

# Full 初始化（执行 migrations rev 1..10；可选补齐缺失演示账号）
export FULL_DSN="postgresql://postgres:isolated_ci@127.0.0.1:55491/postgres"
export XINGFAN_SEED_PASSWORD="replace-with-12plus-char-password"
PYTHONPATH=src python scripts/initialize_sandbox.py --mode full
```

> 重复执行 `initialize_sandbox.py` 仅补充缺失表结构和缺失账号，**绝不清空**既有任务、审批记录、导入批次、账号或 RSI 发布历史。

### Worker 重启与审批恢复演练

1. 在 Full 工作台用 `operator` 发起含 P103 的补货委托调查并补充在途后人工送审（单据进入 `waiting_approval`）。
2. 重启 Worker：`docker compose --profile full restart worker`。
3. 用 `reviewer` 登录同一单据 URL 执行批准。
4. 核对单号唯一、回执仅 1 条、额度仅扣 1 次，且 Trace `approvals_and_recovery` 显示恢复链。

---

## 方式三：Advanced Profile（预留，默认关闭）

```bash
# 可选启用 OTel Collector（仅本机 127.0.0.1:4318，默认不启动）
docker compose --profile full --profile advanced up -d
```

后端外部观测导出默认关闭（`OBSERVABILITY_EXPORT_ENABLED=false`）。即使采集端中断，业务流程与本地评测照常完成。

---

## 方式四：Benchmark 独立无密钥复现

无需启动前端、Docker 或真实 ERP：

```bash
# 旧核心基线（14 道取数 + 2 道澄清）
PYTHONPATH=src python scripts/evaluate_agent.py --out tmp/rules-1.json
PYTHONPATH=src python scripts/evaluate_agent.py --out tmp/rules-2.json

# Xingfan-Eval 150 题冻结基准（dev / holdout 严格按 family 隔离）
PYTHONPATH=src python scripts/evaluate_agent.py --suite xingfan --out tmp/xingfan-150.json
```

实模评测（`--live` / `--faults`）需显式提供模型凭据并在 GitHub Actions 中通过 `workflow_dispatch`（上限 5 题）手动启用，常规 push / PR 永不消耗模型额度。

---

## 升级、回退与故障定位

- **迁移版本**：v1.6 追加 `revisions` 9（`trace_exports`, `eval_runs`, `eval_reviews`）与 10（`rsi_candidates`, `rsi_releases`），不修改既有表。
- **回退保护**：旧程序检测到更新的 `revisions` 会拒绝启动。回退时请关闭 `OBSERVABILITY_EXPORT_ENABLED=false`、停用新增候选发布，保留可读新表的兼容版本，**禁止手动降低 `revisions` 或清库**。
- **免费托管方式**：仍支持 Vercel 前端（Root Directory `frontend`，配置 `NEXT_PUBLIC_API_URL`）+ Render/HF Spaces 后端（`Dockerfile.backend`，务必设置 `DEMO_MODE_ONLY=true`、`ENVIRONMENT=production`）。
- **Nginx SSE 反代**：代理 `/api/` 时务必设置 `proxy_buffering off;`、`proxy_cache off;`、`proxy_read_timeout 120s;`。

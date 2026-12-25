# Xingfan · E-Commerce Operations Agent Platform

[中文说明](README.md) · [v1.6 Delivery Report](docs/v1.6.md) · [Architecture](docs/architecture.md) · [API Reference](docs/api.md) · [Deployment Guide](DEPLOY.md) · [SDD Tasks](.sdd/xingfan-agent/tasks.md)

Xingfan is an AI-native e-commerce operations agent workbench combining deterministic DuckDB analytics, tenant-isolated SQL guards, a sandboxed Pi Agent Core tool loop, multi-agent task delegation, an ERP read-only MCP sandbox, policy RAG/memory review, local redacted tracing, a frozen 150-case benchmark (`Xingfan-Eval`), and controlled per-store RSI (Recursive Self-Improvement).

## Release Status

| Version | Scope | Status |
| --- | --- | --- |
| v1.0 | Workbench & read-only Pi investigation (`TASK-001`–`005`) | Delivered ([docs/v1.0.md](docs/v1.0.md)) |
| v1.1 | Multi-agent roles, declarative Skills & Task Center (`TASK-006`–`010`) | Delivered ([docs/v1.1.md](docs/v1.1.md)) |
| v1.2 | ERP read-only MCP, replenishment grants & approval recovery (`TASK-011`–`017`) | Delivered ([docs/v1.2.md](docs/v1.2.md)) |
| v1.3 | pgvector/Redis/RabbitMQ/MinIO/OTel & policy review (`TASK-030`–`035`, `018`–`019`) | Delivered ([docs/v1.3.md](docs/v1.3.md)) |
| v1.6 | Local Trace, optional export, `Xingfan-Eval` 150, controlled RSI & reproducible delivery (`TASK-020`–`029`) | Delivered ([docs/v1.6.md](docs/v1.6.md)) |
| v1.4–v1.5, v1.7+ | Transaction simulator/CRM, 8-role marketing drafts, declarative workflows, A/B campaigns | Planned in [SDD tasks](.sdd/xingfan-agent/tasks.md) |

## Three Entry Points

1. **Online Demo (Zero login, zero API key, zero shared writes)**
   - Visit the public showcase view (`/?view=demo`) or start locally with `docker compose up -d --build`.
   - Includes four read-only scenarios explicitly labeled `本地规则实时计算` (live deterministic rules) or `合成流程回放` (synthetic replay): **Investigation**, **P103 Restock**, **Fault Recovery**, and **RSI Improvement**.
   - Preview mode rejects `engine="pi"` with HTTP `403` and strips any personal `X-LLM-API-Key` / `api_key`.
2. **Full Stack (Isolated PostgreSQL + pgvector, Redis, RabbitMQ, MinIO, Worker)**
   - Start with `docker compose --profile full up -d --build`.
   - Run the idempotent initializer `python scripts/initialize_sandbox.py --mode full` (with explicit `--seed-password` for dev accounts).
   - Supports operator/reviewer/maintainer/publisher/admin role separation, durable task checkpoints, approval recovery, policy RAG/memory, local Trace, `eval_runs`, and per-store RSI releases/rollbacks.
3. **Independent Benchmark (No frontend, no live ERP, keyless reproducible)**
   ```sh
   PYTHONPATH=src python scripts/evaluate_agent.py --out tmp/rules.json
   PYTHONPATH=src python scripts/evaluate_agent.py --suite xingfan --out tmp/xingfan-150.json
   ```
   - `core` suite runs the legacy 14 retrieval + 2 clarification cases.
   - `xingfan` suite runs the frozen 10-category, 150-case `evals/xingfan/manifest.json` (`dev` / `holdout` strictly isolated by `family`).
   - Live paid model evaluation (`--live`, `--faults`) is opt-in only and never executed by routine CI pushes or PRs.

## Hard Boundaries & Known Limitations

- **No real purchasing, inventory write-back, coupons, or external messaging**: approvals only record sandbox plan state.
- **No auto-approval or self-modifying code**: RSI may only propose diffable text edits for registered Skills or controlled Prompts; forbidden mutations (e.g., treating unknown in-transit as `0`, skipping approval, cross-store access, formula edits) are rejected deterministically.
- **Separate reporting**: deterministic rules, mocked fixtures, live model runs, and fault injections are always reported separately. Unknown token/price cost is kept `unknown` (`null`), never filled as `0`.
- **Optional external observability**: off by default (`OBSERVABILITY_EXPORT_ENABLED=false`). Outages do not interrupt business execution or re-run model calls.
- **Artifacts not yet executed in the local keyless session**: live paid model benchmark runs and recorded walkthrough video are listed explicitly as pending in [docs/v1.6.md](docs/v1.6.md).

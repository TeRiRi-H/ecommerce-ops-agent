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
| v1.4 | Isolated business simulator, CRM customer ledger, import contracts & RFM segments (`TASK-036`–`040`) | Delivered ([docs/v1.4.md](docs/v1.4.md), in-memory demo) |
| v1.5 | 8-role registry, parallel Blackboard replanning & selected-customer marketing drafts (`TASK-041`–`044`) | Delivered ([docs/v1.5.md](docs/v1.5.md), in-memory demo) |
| v1.7 | Declarative workflow compiler, version-locked approvals & daily report template (`TASK-045`–`047`) | Delivered ([docs/v1.7.md](docs/v1.7.md), in-memory demo) |
| v1.8 | Proactive inbox, campaign ledger, A/B closed-loop & 3-perspective navigation (`TASK-048`–`053`) | Delivered ([docs/v1.8.md](docs/v1.8.md), in-memory demo) |
| v2.0 | React Flow visual workflow canvas, dry-run & version rollback (`TASK-054`–`055`) | Delivered ([docs/v2.0.md](docs/v2.0.md), in-memory demo) |
| v2.1 | VIP refund care (C), restricted developer center & isolated fault lab (`TASK-056`–`058`) | Delivered ([docs/v2.1.md](docs/v2.1.md), in-memory demo) |
| v2.2 | Natural-language workflow draft generation & weekly report runner (D) (`TASK-059`–`060`) | Delivered ([docs/v2.2.md](docs/v2.2.md), in-memory demo) |
| v2.3 | Advanced pluggable search projection & Prometheus/Loki/Langfuse adapters (`TASK-061`–`063`) | Delivered ([docs/v2.3.md](docs/v2.3.md), optional profile) |
| v3.0 | Long-horizon Mission & external A2A trust boundary (`TASK-064`) | Candidate Review Only ([review doc](docs/plans/2026-12-25-v3-mission-a2a-review.md)) |

## Three Entry Points

1. **Online Demo (Zero login, zero API key, zero shared writes)**
   - Live deployment: **https://ops.teririh.icu/** (v2.3 read-only preview mode; HTTP redirects to HTTPS).
   - Public scenario showcase: **https://ops.teririh.icu/?view=demo** (6 scenarios covering v1.6 core 4 + v1.8 A/B), or start locally with `docker compose up -d --build`.
   - Includes read-only scenarios explicitly labeled `本地规则实时计算` (live deterministic rules) or `合成流程回放` (synthetic replay): **Investigation**, **P103 Restock**, **Fault Recovery**, **RSI Improvement**, **A · Overstock Campaign**, and **B · High-Value Recall**.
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
- **In-memory showcase scope for v1.4–v2.3**: v1.0–v1.3 and v1.6 persist to PostgreSQL (`full.MIGRATIONS` rev 1–10) with real middleware in CI. v1.4–v1.5 and v1.7–v2.3 demo modules (`src/app/modules/*`) use isolated in-memory state seeded on startup (suitable for demo/showcase; state resets on backend restart).
- **Optional external observability**: off by default (`OBSERVABILITY_EXPORT_ENABLED=false`). Outages do not interrupt business execution or re-run model calls.
- **Verification & pending manual artifacts**: see [docs/final-verification.md](docs/final-verification.md) for clean-baseline test runs, CI records, and live-site checks. Live paid model runs on `Xingfan-Eval` 150 and walkthrough video recording remain opt-in/manual.

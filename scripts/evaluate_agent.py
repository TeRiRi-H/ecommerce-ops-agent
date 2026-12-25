"""Run a bounded evaluation. The report never contains credentials, raw completions or customer data."""
import argparse
import asyncio
import json
import os
import sys
from unittest.mock import patch
from openai import AsyncOpenAI
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app.services.agent_eval import CASES, evaluate, evaluate_case, SNAPSHOT
from app.services.ecommerce_seed import init_ecommerce_sandbox


async def exercise_repair(cfg, progress):
    """Corrupt one argument per scenario in this process only. Use real model retries."""
    scenarios = [
        (CASES[0], "wrong_period", {"period": "今天"}),
        (CASES[3], "wrong_channel", {"channel": "全店"}),
        (CASES[2], "extra_argument", {"extra": True}),
    ]
    results = []
    with init_ecommerce_sandbox(":memory:", as_of=SNAPSHOT) as conn:
        for case, fault, override in scenarios:
            injected = False

            class FaultClient(AsyncOpenAI):
                async def __aenter__(self):
                    client = await super().__aenter__()
                    original = client.chat.completions.create

                    async def create(**kwargs):
                        nonlocal injected
                        response = await original(**kwargs)
                        calls = response.choices[0].message.tool_calls
                        if calls and not injected and calls[0].function.name == case.tools[0]:
                            fn = calls[0].function
                            args = json.loads(fn.arguments)
                            if all(args.get(k) != v for k, v in override.items()):
                                fn.arguments = json.dumps({**args, **override}, ensure_ascii=False)
                                injected = True
                        return response

                    client.chat.completions.create = create
                    return client

            with patch("app.services.tool_agent.AsyncOpenAI", FaultClient):
                item = await evaluate_case(conn, case, cfg)
            item.update(fault=fault, injected=injected)
            progress(item)
            results.append(item)
    return {
        "snapshot": SNAPSHOT.isoformat(), "mode": "fault_injection", "model": cfg["model"],
        "planned": len(scenarios), "injected": sum(r["injected"] for r in results),
        "recovered": sum(r["injected"] and not r["first_pass"] and r["final_pass"] for r in results),
        "model_calls": sum(r["model_calls"] for r in results),
        "tokens": sum(r["tokens"] or 0 for r in results), "results": results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=("core", "xingfan"), default="core",
                        help="core runs legacy 14+2 baseline; xingfan runs frozen 150-case manifest")
    parser.add_argument("--split", choices=("all", "baseline", "dev", "holdout"), default="all",
                        help="Optional split filter when --suite xingfan")
    parser.add_argument("--live", action="store_true", help="Use a paid model, no automatic fallback")
    parser.add_argument("--faults", action="store_true", help="Separate three-case live fault injection run")
    parser.add_argument("--key-file", type=Path, help="Local DeepSeek key file. Only sent to api.deepseek.com.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", type=Path, default=Path("tmp/agent-report.json"))
    args = parser.parse_args()

    if args.suite == "xingfan":
        if args.live or args.faults or args.key_file:
            parser.error("--suite xingfan currently runs the deterministic keyless rules benchmark only.")
        from app.services.evaluation.scoring import run_benchmark

        report = run_benchmark(mode="rules", split=args.split, limit=args.limit)
        args.out.parent.mkdir(exist_ok=True, parents=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print({key: value for key, value in report.items() if key != "results"})
        if not report["manifest_valid"] or report["executed"] != report["planned"] or report["final_pass"] != report["executed"]:
            sys.exit(1)
        return

    limit = args.limit if args.limit is not None else len(CASES)
    if limit < 1 or limit > len(CASES):
        parser.error(f"--limit for core suite must be between 1 and {len(CASES)}")
    cfg = {}
    if args.live:
        if args.key_file:
            cfg = {"api_key": args.key_file.read_text(encoding="utf-8-sig").strip(),
                   "base_url": "https://api.deepseek.com", "model": "deepseek-flash"}
        else:
            cfg = {"api_key": os.environ.get("OPENAI_API_KEY"),
                   "base_url": os.environ["OPENAI_BASE_URL"], "model": os.environ["OPENAI_MODEL"]}
        if not cfg["api_key"]:
            parser.error("No model key configured.")
    elif args.key_file:
        parser.error("--key-file requires --live")

    def progress(item):
        print(item["question"], item["actual"], item["failure"] or "PASS", item["errors"], flush=True)

    if args.faults and not args.live:
        parser.error("--faults requires --live")
    report = asyncio.run(exercise_repair(cfg, progress) if args.faults else evaluate(cfg, limit, progress))
    from app.services.evaluation.scoring import _git_commit, _percentile

    report["git_commit"] = _git_commit()
    if "results" in report:
        delays = [int(r["elapsed_ms"]) for r in report["results"] if "elapsed_ms" in r]
        report["p50_ms"] = _percentile(delays, 50)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print({key: value for key, value in report.items() if key != "results"})
    if args.faults and report["recovered"] != report["planned"]:
        sys.exit(1)
    if len(report["results"]) != report["planned"] or not all(r["final_pass"] for r in report["results"]):
        sys.exit(1)


if __name__ == "__main__":
    main()

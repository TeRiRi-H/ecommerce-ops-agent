"""Only named, operator-verified server profiles can be bound to tasks."""
import hashlib
import json
import os
import re
import subprocess
import time

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.config import get_settings
from app.services import full, task_store as tasks
from app.services.runtime.pi import ENTRY
from app.services.skill_catalog import ACCESS

REQUIRED = {"tools", "structured", "stream", "usage"}
TRANSIENT = {"rate_limit", "timeout", "unavailable"}
RESERVE = 4096


class Stop(Exception):
    pass


def profile(name, store):
    cfg = get_settings()
    p = cfg.full_models.get(name, {})
    secret = p.get("credential", "")
    if (cfg.demo_mode_only or not p.get("enabled") or store not in p.get("stores", [])
            or not re.fullmatch(r"FULL_KEY_[A-Z0-9_]+", secret) or not os.getenv(secret)):
        raise Stop("凭据停用或店铺未授权")
    if not REQUIRED.issubset(p.get("verified", [])):
        raise Stop("模型能力未通过验证")
    return p


def fingerprint(p):
    return hashlib.sha256(json.dumps(p, sort_keys=True).encode()).hexdigest()


def settings(db, store):
    row = db.execute("""SELECT config,version FROM bindings WHERE space=%s AND store_id=%s
        ORDER BY version DESC LIMIT 1""", (full.space(), store)).fetchone()
    return row or {"version": 0, "config": {"default": "deepseek", "roles": {}, "fallback": None}}


def snapshot(db, store):
    binding = settings(db, store)
    config = binding["config"]
    names = set(config["roles"].values()) | {config["default"]}
    if config["fallback"]:
        names.add(config["fallback"])
    cfg = get_settings()
    if not cfg.full_models and not binding["version"]:
        return {"engine": "rules", "version": 0}
    try:
        hashes = {name: fingerprint(profile(name, store)) for name in names}
    except Stop as exc:
        raise HTTPException(409, str(exc)) from None
    return {**binding, "engine": "pi", "profiles": hashes}


def options(store):
    values = []
    for name, item in get_settings().full_models.items():
        if store not in item.get("stores", []):
            continue
        try:
            profile(name, store)
            reason = ""
        except Stop as exc:
            reason = str(exc)
        values.append({"name": name, "verified": sorted(REQUIRED.intersection(item.get("verified", []))),
                       "reason": reason})
    return values


def configure(db, store, body):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (full.space()+":"+store,))
    current = settings(db, store)
    if body.expected_version != current["version"]:
        raise HTTPException(409, "配置已更新，请刷新")
    if not set(body.roles) <= ACCESS.keys():
        raise HTTPException(422, "未知角色")
    config = body.model_dump(exclude={"expected_version"})
    db.execute("INSERT INTO bindings VALUES (%s,%s,%s,%s)",
               (full.space(), store, current["version"]+1, Jsonb(config)))
    snapshot(db, store)
    return settings(db, store)


def limits(spec):
    simple = len(spec["topics"]) == 1
    hard = get_settings().full_cost_limit_micro
    return {**({"micro": hard} if hard is not None else {}), "models": 4 if simple else 20, "tools": 3 if simple else 30, "tokens": 50000,
            "seconds": 300, "children": 0 if simple else 3}


def ledger(db, task, lock=False):
    return db.execute("""SELECT usage FROM budgets WHERE space=%s AND store_id=%s AND budget_id=%s"""
                      + (" FOR UPDATE" if lock else ""),
                      (task["space"], task["store_id"], task["budget_id"])).fetchone()["usage"]


def save(db, task, usage):
    db.execute("UPDATE budgets SET usage=%s WHERE space=%s AND store_id=%s AND budget_id=%s",
               (Jsonb(usage), task["space"], task["store_id"], task["budget_id"]))


def reserve(job, **amounts):
    with full.database() as db:
        task = tasks.fenced(db, job)
        tasks.check_owner(db, task)
        usage = ledger(db, task, True)
        bounds = limits(task["spec"])
        if "models" in amounts and "micro" in bounds and usage.get("unknown"):
            raise Stop("上次用量未知，暂停付费调用")
        if "children" in amounts:
            # Resuming the same specialist does not allocate a new delegation slot.
            amounts["children"] = max(0, amounts["children"] - usage.get("children", 0))
        if usage.get("seconds", 0) >= bounds["seconds"]:
            raise Stop("任务执行时间已耗尽")
        for name, n in amounts.items():
            usage[name] = usage.get(name, 0) + n
            if name in bounds and usage[name] > bounds[name]:
                raise Stop("任务预算不足")
        save(db, task, usage)
        return usage


def invoke(p, start):
    env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","TEMP","TMP","WINDIR"}}
    payload = {**start, "single": True, "model": p["model"], "base_url": p["base_url"],
               "api_key": os.environ[p["credential"]]}
    try:
        result = subprocess.run(["node", str(ENTRY)], input=(json.dumps(payload)+"\n").encode(),
                                capture_output=True, env=env, timeout=52, check=True)
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    except (ValueError, OSError, subprocess.CalledProcessError):
        return {"error": "runtime"}


def record(job, run_id, entry, reply, ceiling):
    # Account for an in-flight call even if cancelled. Never publish a late result.
    with full.database() as db:
        task = full.task_row(db, job["task_id"], True)
        usage = ledger(db, task, True)
        actual = reply.get("tokens")
        if actual:
            usage["tokens"] += actual - RESERVE
        else:
            usage["unknown"] = usage.get("unknown", 0) + 1
        usage["seconds"] -= max(0, 55 - entry["ms"]/1000)
        cost = entry["cost_micro"]
        if cost is not None and ceiling is not None:
            usage["micro"] += cost - ceiling
        usage.setdefault("attempts", []).append(entry)
        save(db, task, usage)
        if task["lease"] == job["lease"]:
            full.emit(db, task, "task.usage", run_id=run_id, error=entry["error"])


def propose(job, role, start, fixed=False):
    binding = job["spec"]["binding"]
    config = binding["config"]
    primary = config["roles"].get(role, config["default"])
    backup = config["fallback"]
    if len(json.dumps(start, ensure_ascii=False).encode()) > 3000:
        raise Stop("请求超出可预留范围")
    error = ""
    for name in [primary, *([backup] if backup and backup != primary and not fixed else [])]:
        p = profile(name, job["store_id"])
        if fingerprint(p) != binding["profiles"].get(name):
            raise Stop("模型配置已变更")
        price = p.get("micro_per_token")
        ceiling = price * RESERVE if isinstance(price, int) and price > 0 else None
        hard = get_settings().full_cost_limit_micro
        if hard is not None and ceiling is None:
            raise Stop("费用上限无法核定")
        usage = reserve(job, models=1, tokens=RESERVE, seconds=55, **({"micro": ceiling} if ceiling else {}))
        before = time.monotonic()
        reply = invoke(p, start)
        reason = reply.get("error", "")
        failure_category = reason if reason in TRANSIENT else ("runtime" if reason else "")
        entry = {"run_id": start["run_id"], "role": role, "engine": "pi",
                 "requested": primary, "actual": name,
                 "attempt": usage["models"], "version": binding["version"], "switch": error,
                 "error": reason, "failure_category": failure_category,
                 "ms": int((time.monotonic()-before)*1000),
                 "input": reply.get("input"), "output": reply.get("output"),
                 "price_version": p.get("price_version") if ceiling is not None else None,
                 "cost_micro": price * reply["tokens"] if ceiling and reply.get("tokens") else None}
        record(job, start["run_id"], entry, reply, ceiling)
        if (reply.get("tokens") or 0) > RESERVE:
            raise Stop("实际用量超出预留")
        if not reason:
            return reply
        error = reason
        if error not in TRANSIENT:
            break
    raise Stop("模型请求失败 · " + error)

"""CRM 360, RFM segments, imports, follow-ups, and isolated simulation replay endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from app.modules.crm.imports import CustomerImportStore
from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService
from app.modules.simulator.engine import SimulationEngine, StaleGenerationError
from app.services.accounts import Identity

router = APIRouter(tags=["crm"])

# Isolated in-memory demo/sandbox CRM state seeded with deterministic 365-day fixtures.
_LEDGER = CrmLedger(space="demo")
_PROFILES = CrmProfileService(_LEDGER)
_IMPORTS = CustomerImportStore(_LEDGER)
_SIMS: dict[str, SimulationEngine] = {}


def _bootstrap() -> None:
    if _LEDGER.customers:
        return
    samples = [
        ("store_001", "微信小程序", "u101", "林知遥", "ORD-S1-1", 150000, "2026-10-20", True),
        ("store_001", "抖音小店", "u102", "顾辰安", "ORD-S1-2", 120000, "2026-10-27", True),
        ("store_001", "天猫旗舰", "u103", "苏明月", "ORD-S1-3", 100000, "2026-10-20", True),
        ("store_001", "微信小程序", "u104", "周既白", "ORD-S1-4", 180000, "2026-09-15", False),
        ("store_002", "微信小程序", "u201", "陈念初", "ORD-S2-1", 135000, "2026-10-10", True),
    ]
    for sid, ch, ext, name, oid, cents, day, opt_in in samples:
        _LEDGER.ensure_customer(sid, ch, ext, name=name, marketing_opt_in=opt_in)
        _LEDGER.seed_stock(sid, "P103", 50)
        _LEDGER.apply_order_paid(
            sid, order_id=oid, channel=ch, external_id=ext,
            amount_cents=cents, occurred_at=day, sku="P103", qty=1,
        )


def _sim(store_id: str) -> SimulationEngine:
    if store_id not in _SIMS:
        _SIMS[store_id] = SimulationEngine(store_id, space="demo", seed=20261225, virtual_clock="2026-12-25")
    return _SIMS[store_id]


def get_crm_services() -> tuple[CrmLedger, CrmProfileService]:
    _bootstrap()
    return _LEDGER, _PROFILES


def _require_writer(user: Identity, store: str) -> None:
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览访客禁止写入共享 CRM 或模拟库")


@router.get("/crm/{store}/overview")
def overview(store: str, user: Identity, as_of: str = Query(default="2026-12-25")):
    user.check(store)
    _bootstrap()
    sim = _sim(store)
    profiles = _PROFILES.list_profiles(store, as_of=as_of)
    segments = [
        {**v, "customer_ids": list(v["customer_ids"])}
        for (sid, _), v in _PROFILES.segments.items() if sid == store
    ]
    followups = [f for f in _PROFILES.followups if f["store_id"] == store]
    return {
        "store_id": store,
        "as_of": as_of,
        "simulation_generation": sim.generation,
        "simulation_digest": sim.digest(),
        "customer_count": len(profiles),
        "dormant_high_value": sum(1 for p in profiles if p["rfm"].get("high_value_dormant")),
        "customers": profiles,
        "segments": segments,
        "followups": followups,
        "anonymous_summary": _LEDGER.anonymous_summary.get(store, {"orders": 0, "gmv_cents": 0}),
    }


@router.get("/crm/{store}/customers")
def list_customers(store: str, user: Identity, as_of: str = Query(default="2026-12-25")):
    user.check(store)
    _bootstrap()
    return {"store_id": store, "as_of": as_of, "customers": _PROFILES.list_profiles(store, as_of=as_of)}


class SegmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    as_of: str = "2026-12-25"
    min_recency_days: int | None = Field(default=None, ge=0)
    min_monetary_cents: int | None = Field(default=None, ge=0)
    require_opt_in: bool = False
    tag_filter: str | None = None


@router.post("/crm/{store}/segments", status_code=201)
def create_segment(store: str, body: SegmentBody, user: Identity):
    _require_writer(user, store)
    _bootstrap()
    return _PROFILES.freeze_segment(
        store,
        name=body.name,
        as_of=body.as_of,
        min_recency_days=body.min_recency_days,
        min_monetary_cents=body.min_monetary_cents,
        require_opt_in=body.require_opt_in,
        tag_filter=body.tag_filter,
    )


class FollowupBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: str = Field(min_length=1, max_length=64)
    remind_on: str
    note: str = Field(min_length=1, max_length=300)
    outcome: str = Field(default="pending", max_length=60)


@router.post("/crm/{store}/followups", status_code=201)
def create_followup(store: str, body: FollowupBody, user: Identity):
    _require_writer(user, store)
    _bootstrap()
    try:
        return _PROFILES.add_followup(
            store, body.customer_id, owner=user.name,
            remind_on=body.remind_on, note=body.note, outcome=body.outcome,
        )
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None


@router.post("/crm/{store}/imports/preview")
def preview_import(store: str, user: Identity, file: UploadFile = File(...)):
    _require_writer(user, store)
    _bootstrap()
    raw = file.file.read(2_000_000)
    try:
        return _IMPORTS.preview(store, raw, file.filename or "customers.csv")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


class ActivateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=128)
    previous: str = ""


@router.post("/crm/{store}/imports/activate")
def activate_import(store: str, body: ActivateBody, user: Identity):
    _require_writer(user, store)
    _bootstrap()
    try:
        return _IMPORTS.activate(store, body.version, previous=body.previous)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from None


class SimEventBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
    generation: int | None = None
    event_id: str | None = None


@router.post("/simulations/{store}/events", status_code=202)
def inject_sim_event(store: str, body: SimEventBody, user: Identity):
    _require_writer(user, store)
    _bootstrap()
    sim = _sim(store)
    try:
        res = sim.inject(body.event_type, body.payload, generation=body.generation, event_id=body.event_id)
    except StaleGenerationError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

    if not res.get("duplicate"):
        if body.event_type == "order.paid":
            p = body.payload
            _LEDGER.apply_order_paid(
                store, order_id=str(p.get("order_id", res["event_id"])),
                channel=str(p.get("channel", "微信小程序")),
                external_id=p.get("external_id"),
                amount_cents=int(p.get("amount_cents", 0)),
                occurred_at=res["occurred_at"],
                sku=p.get("sku"), qty=int(p.get("qty", 1)),
            )
        elif body.event_type == "order.refunded":
            p = body.payload
            try:
                _LEDGER.apply_order_refunded(
                    store, order_id=str(p["order_id"]),
                    refund_id=str(p.get("refund_id", res["event_id"])),
                    refund_cents=int(p.get("refund_cents", 0)),
                )
            except (KeyError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from None
    return {**res, "digest": sim.digest()}


@router.post("/simulations/{store}/reset")
def reset_sim(store: str, user: Identity):
    _require_writer(user, store)
    return _sim(store).reset()


@router.post("/simulations/{store}/replay")
def replay_sim(store: str, user: Identity, order_count: int = Query(default=10, ge=1, le=200)):
    _require_writer(user, store)
    sim = SimulationEngine(store, space="replay", seed=20261225, virtual_clock="2026-12-25")
    sim.generate_seeded_scenario(order_count)
    return {"store_id": store, "order_count": order_count, "generation": sim.generation, "digest": sim.digest(), "metrics": sim.metrics}

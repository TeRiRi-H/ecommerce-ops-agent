"""Deterministic business simulator: fixed seed, virtual clock, generation switch, event replay."""
from __future__ import annotations

import hashlib
import json
import random
from datetime import date, datetime, timedelta, timezone
from typing import Any

EVENT_TYPES = frozenset({
    "register",
    "browse",
    "add_to_cart",
    "order.paid",
    "order.refunded",
    "inventory.changed",
    "campaign.response",
    "sales.spike",
    "customer.dormant",
})


class StaleGenerationError(ValueError):
    """Raised when an event belongs to an obsolete simulation generation."""


class SimulationEngine:
    """Isolated per-(space, store_id) simulator. Never mutates shared production tables."""

    def __init__(
        self,
        store_id: str,
        *,
        space: str = "default",
        seed: int = 20261225,
        virtual_clock: str = "2026-12-25",
        history_days: int = 365,
    ) -> None:
        self.space = space
        self.store_id = store_id
        self.seed = seed
        self.virtual_clock = virtual_clock
        self.history_days = history_days
        self.generation = 1
        self._rng = random.Random(f"{space}:{store_id}:{seed}:{self.generation}")
        self.events: list[dict[str, Any]] = []
        self.audit_resets: list[dict[str, Any]] = []
        self.metrics: dict[str, int] = {
            "registrations": 0,
            "browses": 0,
            "cart_adds": 0,
            "paid_orders": 0,
            "refunds": 0,
            "inventory_changes": 0,
            "campaign_responses": 0,
            "sales_spikes": 0,
            "dormant_marks": 0,
        }
        self._seq = 0
        self._seen_event_ids: set[str] = set()
        self.ledger: dict[str, dict[str, Any]] = {}

    @property
    def insufficient_history_for_60d_dormant(self) -> bool:
        """Legacy 30-day ecommerce_seed snapshots cannot infer 60-day dormancy."""
        return self.history_days < 60

    def advance_clock(self, days: int) -> str:
        cur = date.fromisoformat(self.virtual_clock)
        self.virtual_clock = (cur + timedelta(days=days)).isoformat()
        return self.virtual_clock

    def inject(self, event_type: str, payload: dict[str, Any], *, generation: int | None = None, event_id: str | None = None) -> dict[str, Any]:
        if event_type not in EVENT_TYPES:
            raise ValueError(f"未登记的模拟事件：{event_type}")
        gen = self.generation if generation is None else generation
        if gen != self.generation:
            raise StaleGenerationError(f"事件代次过期：收到 gen={gen}，当前 gen={self.generation}")
        if event_type == "customer.dormant" and self.insufficient_history_for_60d_dormant:
            raise ValueError("历史跨度不足 60 天（如旧 30 天样本），不能推断 60 天沉睡")

        self._seq += 1
        eid = event_id or f"sim-{self.generation}-{self._seq:06d}"
        if eid in self._seen_event_ids:
            return {"event_id": eid, "duplicate": True, "generation": self.generation}
        self._seen_event_ids.add(eid)

        record = {
            "event_id": eid,
            "type": event_type,
            "space": self.space,
            "store_id": self.store_id,
            "generation": self.generation,
            "occurred_at": payload.get("occurred_at") or self.virtual_clock,
            "payload": dict(payload),
        }
        self.events.append(record)
        key_map = {
            "register": "registrations",
            "browse": "browses",
            "add_to_cart": "cart_adds",
            "order.paid": "paid_orders",
            "order.refunded": "refunds",
            "inventory.changed": "inventory_changes",
            "campaign.response": "campaign_responses",
            "sales.spike": "sales_spikes",
            "customer.dormant": "dormant_marks",
        }
        self.metrics[key_map[event_type]] += 1
        if event_type == "order.paid":
            oid = str(payload.get("order_id") or eid)
            self.ledger[oid] = {"status": "paid", "amount_cents": int(payload.get("amount_cents", 0))}
        elif event_type == "order.refunded":
            oid = str(payload.get("order_id") or eid)
            self.ledger[oid] = {
                "status": "refunded",
                "amount_cents": int(payload.get("refund_cents", payload.get("amount_cents", 0))),
            }
        return {"event_id": eid, "duplicate": False, "generation": self.generation, "occurred_at": record["occurred_at"]}

    def reset(self, *, virtual_clock: str | None = None, reason: str = "manual_reset") -> dict[str, Any]:
        """Atomically advance generation, discard active projection, retain audit record."""
        prev_gen = self.generation
        self.audit_resets.append({
            "previous_generation": prev_gen,
            "previous_events": len(self.events),
            "previous_digest": self.digest(),
            "reason": reason,
            "reset_at": datetime.now(timezone.utc).isoformat(),
        })
        self.generation += 1
        if virtual_clock:
            self.virtual_clock = virtual_clock
        self._rng = random.Random(f"{self.space}:{self.store_id}:{self.seed}:{self.generation}")
        self.events = []
        self.ledger = {}
        self._seen_event_ids = set()
        self._seq = 0
        for k in self.metrics:
            self.metrics[k] = 0
        return {"store_id": self.store_id, "previous_generation": prev_gen, "generation": self.generation, "virtual_clock": self.virtual_clock}

    def generate_seeded_scenario(self, order_count: int = 10) -> list[dict[str, Any]]:
        """Generate deterministic synthetic events driven by the fixed seed."""
        base = date.fromisoformat(self.virtual_clock)
        generated: list[dict[str, Any]] = []
        for idx in range(1, order_count + 1):
            cust_idx = self._rng.randint(1, max(3, min(order_count, 8)))
            sku = f"P10{self._rng.randint(1, 6)}"
            amount = self._rng.choice([12000, 27900, 32900, 59900])
            day = (base - timedelta(days=self._rng.randint(0, 75))).isoformat()
            ev = {
                "event_id": f"seed-{self.seed}-{self.generation}-{idx:04d}",
                "type": "order.paid",
                "payload": {
                    "order_id": f"ORD-{self.seed}-{idx:04d}",
                    "external_id": f"ext_{cust_idx:03d}",
                    "channel": self._rng.choice(["微信小程序", "抖音小店", "天猫旗舰"]),
                    "sku": sku,
                    "qty": 1,
                    "amount_cents": amount,
                    "occurred_at": day,
                },
            }
            self.inject(ev["type"], ev["payload"], event_id=ev["event_id"])
            generated.append(ev)
        return generated

    def digest(self) -> str:
        """Deterministic SHA256 digest of business state independent of wall clock."""
        canonical = json.dumps(
            {
                "space": self.space,
                "store_id": self.store_id,
                "seed": self.seed,
                "virtual_clock": self.virtual_clock,
                "history_days": self.history_days,
                "metrics": self.metrics,
                "events": [
                    {"event_id": e["event_id"], "type": e["type"], "occurred_at": e["occurred_at"], "payload": e["payload"]}
                    for e in self.events
                ],
                "ledger": self.ledger,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

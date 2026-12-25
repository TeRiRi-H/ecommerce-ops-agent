"""360 customer profiles, tagged sources, exact RFM, lifecycle, frozen segments, and follow-ups."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import uuid4

from app.modules.crm.ledger import CrmLedger


class CrmProfileService:
    """Projects profiles, RFM metrics, immutable segment snapshots, and follow-ups."""

    def __init__(self, ledger: CrmLedger) -> None:
        self.ledger = ledger
        self.segments: dict[tuple[str, str], dict[str, Any]] = {}
        self.followups: list[dict[str, Any]] = []

    def compute_rfm(self, store_id: str, customer_id: str, *, as_of: str) -> dict[str, Any]:
        """R=days since last net-positive paid order, F=valid orders in 365d, M=net paid cents in 365d."""
        today = date.fromisoformat(as_of)
        cutoff = today - timedelta(days=365)
        orders = [
            o for o in self.ledger.customer_orders(store_id, customer_id)
            if (o["paid_cents"] - o["refunded_cents"]) > 0
            and cutoff <= date.fromisoformat(o["occurred_at"]) <= today
        ]
        if not orders:
            return {"recency_days": None, "frequency": 0, "monetary_cents": 0, "lifecycle": "no_net_order"}
        latest = max(date.fromisoformat(o["occurred_at"]) for o in orders)
        recency = (today - latest).days
        freq = len({o["order_id"] for o in orders})
        monetary = sum(o["paid_cents"] - o["refunded_cents"] for o in orders)
        lifecycle = "churned" if recency >= 180 else ("dormant" if recency >= 60 else "active")
        return {
            "recency_days": recency,
            "frequency": freq,
            "monetary_cents": monetary,
            "lifecycle": lifecycle,
            "high_value_dormant": recency >= 60 and monetary > 100_000,
        }

    def profile_360(self, store_id: str, customer_id: str, *, as_of: str) -> dict[str, Any]:
        cust = self.ledger.customers.get((store_id, customer_id))
        if not cust:
            raise KeyError("客户不存在或无权访问")
        return {
            **cust,
            "rfm": self.compute_rfm(store_id, customer_id, as_of=as_of),
            "orders": self.ledger.customer_orders(store_id, customer_id),
            "points_history": [
                p for p in self.ledger.points_ledger
                if p["store_id"] == store_id and p["customer_id"] == customer_id
            ],
            "followups": [
                f for f in self.followups
                if f["store_id"] == store_id and f["customer_id"] == customer_id
            ],
        }

    def list_profiles(self, store_id: str, *, as_of: str) -> list[dict[str, Any]]:
        return [
            self.profile_360(store_id, c["customer_id"], as_of=as_of)
            for c in self.ledger.store_customers(store_id)
        ]

    def add_tag(self, store_id: str, customer_id: str, *, value: str, source: str, actor: str) -> dict[str, Any]:
        if source not in ("manual", "rule", "ai_suggested"):
            raise ValueError("无效标签来源")
        cust = self.ledger.customers.get((store_id, customer_id))
        if not cust:
            raise KeyError("客户不存在或无权访问")
        tag = {"value": value.strip(), "source": source, "by": actor}
        cust["tags"] = [t for t in cust["tags"] if not (t["value"] == tag["value"] and t["source"] == source)] + [tag]
        cust["version"] += 1
        return dict(cust)

    def freeze_segment(
        self,
        store_id: str,
        *,
        name: str,
        as_of: str,
        min_recency_days: int | None = None,
        min_monetary_cents: int | None = None,
        require_opt_in: bool = False,
        tag_filter: str | None = None,
    ) -> dict[str, Any]:
        """Freeze an immutable snapshot of customer IDs; later tag edits do not mutate it."""
        matched: list[str] = []
        excluded: dict[str, str] = {}
        for cust in self.ledger.store_customers(store_id):
            cid = cust["customer_id"]
            rfm = self.compute_rfm(store_id, cid, as_of=as_of)
            if require_opt_in and not cust["marketing_opt_in"]:
                excluded[cid] = "已退订"
                continue
            if tag_filter and not any(t["value"] == tag_filter for t in cust["tags"]):
                excluded[cid] = "缺少标签"
                continue
            if min_recency_days is not None and (rfm["recency_days"] is None or rfm["recency_days"] < min_recency_days):
                excluded[cid] = f"未满 {min_recency_days} 天"
                continue
            if min_monetary_cents is not None and rfm["monetary_cents"] <= min_monetary_cents:
                excluded[cid] = f"净消费未超 {min_monetary_cents} 分"
                continue
            matched.append(cid)
        sid = "seg-" + uuid4().hex[:10]
        snap = {
            "segment_id": sid,
            "store_id": store_id,
            "name": name,
            "as_of": as_of,
            "filter": {
                "min_recency_days": min_recency_days,
                "min_monetary_cents": min_monetary_cents,
                "require_opt_in": require_opt_in,
                "tag_filter": tag_filter,
            },
            "customer_ids": tuple(sorted(matched)),
            "excluded": excluded,
            "count": len(matched),
            "version": 1,
        }
        self.segments[(store_id, sid)] = snap
        return {**snap, "customer_ids": list(snap["customer_ids"])}

    def get_segment(self, store_id: str, segment_id: str) -> dict[str, Any]:
        snap = self.segments.get((store_id, segment_id))
        if not snap:
            raise KeyError("分群快照不存在")
        return {**snap, "customer_ids": list(snap["customer_ids"])}

    def add_followup(
        self,
        store_id: str,
        customer_id: str,
        *,
        owner: str,
        remind_on: str,
        note: str,
        outcome: str = "pending",
    ) -> dict[str, Any]:
        if (store_id, customer_id) not in self.ledger.customers:
            raise KeyError("客户不存在或无权访问")
        rec = {
            "followup_id": "fu-" + uuid4().hex[:10],
            "store_id": store_id,
            "customer_id": customer_id,
            "owner": owner,
            "remind_on": remind_on,
            "note": note,
            "outcome": outcome,
        }
        self.followups.append(rec)
        return rec

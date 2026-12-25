"""Tenant-isolated customer identity mapping, idempotent payment/refund & points ledger."""
from __future__ import annotations

import hashlib
from typing import Any


def customer_key(space: str, store_id: str, channel: str, external_id: str) -> str:
    raw = f"{space}|{store_id}|{channel}|{external_id}"
    return "C-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


class CrmLedger:
    """Authoritative simulated customer, order, refund, stock, points, and growth ledger."""

    def __init__(self, space: str = "default") -> None:
        self.space = space
        self.customers: dict[tuple[str, str], dict[str, Any]] = {}
        self.orders: dict[tuple[str, str], dict[str, Any]] = {}
        self.seen_payments: set[tuple[str, str]] = set()
        self.seen_refunds: set[tuple[str, str]] = set()
        self.pending_refunds: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.points_ledger: list[dict[str, Any]] = []
        self.stock: dict[tuple[str, str], int] = {}
        self.anonymous_summary: dict[str, dict[str, int]] = {}

    def seed_stock(self, store_id: str, sku: str, qty: int) -> None:
        self.stock[(store_id, sku)] = int(qty)

    def ensure_customer(
        self, store_id: str, channel: str, external_id: str, *, name: str = "", marketing_opt_in: bool = True
    ) -> dict[str, Any]:
        cid = customer_key(self.space, store_id, channel, external_id)
        key = (store_id, cid)
        if key not in self.customers:
            self.customers[key] = {
                "customer_id": cid,
                "space": self.space,
                "store_id": store_id,
                "channel": channel,
                "external_id": external_id,
                "name": name or f"客户-{external_id}",
                "points": 0,
                "growth": 0,
                "tier": "新客",
                "marketing_opt_in": marketing_opt_in,
                "tags": [],  # {"value": str, "source": "manual"|"rule"|"ai_suggested", "by": str}
                "version": 1,
            }
        return self.customers[key]

    def _update_tier(self, cust: dict[str, Any]) -> None:
        g = cust["growth"]
        cust["tier"] = "VIP" if g >= 1000 else ("复购会员" if g >= 300 else "新客")

    def _record_points(self, store_id: str, cid: str, ref: str, delta_points: int, delta_growth: int, reason: str) -> None:
        cust = self.customers[(store_id, cid)]
        cust["points"] = max(0, cust["points"] + delta_points)
        cust["growth"] = max(0, cust["growth"] + delta_growth)
        self._update_tier(cust)
        cust["version"] += 1
        self.points_ledger.append({
            "store_id": store_id,
            "customer_id": cid,
            "ref": ref,
            "delta_points": delta_points,
            "delta_growth": delta_growth,
            "balance_points": cust["points"],
            "balance_growth": cust["growth"],
            "reason": reason,
        })

    def apply_order_paid(
        self,
        store_id: str,
        *,
        order_id: str,
        channel: str,
        external_id: str | None,
        amount_cents: int,
        occurred_at: str,
        sku: str | None = None,
        qty: int = 1,
    ) -> dict[str, Any]:
        if amount_cents < 0 or qty < 0:
            raise ValueError("金额或件数不能为负")
        okey = (store_id, order_id)
        if okey in self.seen_payments:
            return {"status": "duplicate", "order_id": order_id}
        self.seen_payments.add(okey)

        # Orders without stable external customer identity only contribute to store aggregates.
        if not external_id:
            agg = self.anonymous_summary.setdefault(store_id, {"orders": 0, "gmv_cents": 0, "refund_cents": 0})
            agg["orders"] += 1
            agg["gmv_cents"] += amount_cents
            return {"status": "anonymous_aggregated", "order_id": order_id}

        cust = self.ensure_customer(store_id, channel, external_id)
        cid = cust["customer_id"]
        order = {
            "order_id": order_id,
            "store_id": store_id,
            "customer_id": cid,
            "channel": channel,
            "sku": sku,
            "qty": qty,
            "paid_cents": amount_cents,
            "refunded_cents": 0,
            "points_awarded": amount_cents // 100,
            "points_reversed": 0,
            "growth_awarded": amount_cents // 100,
            "growth_reversed": 0,
            "occurred_at": occurred_at,
            "version": 1,
        }
        self.orders[okey] = order
        if sku is not None and (store_id, sku) in self.stock:
            self.stock[(store_id, sku)] = max(0, self.stock[(store_id, sku)] - qty)
        self._record_points(store_id, cid, f"paid:{order_id}", order["points_awarded"], order["growth_awarded"], "order.paid")

        # Reconcile any refund that arrived before payment.
        if okey in self.pending_refunds:
            queued = self.pending_refunds.pop(okey)
            for ref in queued:
                self._settle_refund(order, ref["refund_id"], ref["refund_cents"])

        return {
            "status": "applied",
            "order_id": order_id,
            "customer_id": cid,
            "net_cents": order["paid_cents"] - order["refunded_cents"],
        }

    def _settle_refund(self, order: dict[str, Any], refund_id: str, refund_cents: int) -> dict[str, Any]:
        remaining = order["paid_cents"] - order["refunded_cents"]
        if refund_cents > remaining:
            raise ValueError(f"退款超额：订单 {order['order_id']} 剩余 {remaining} 分，申请退 {refund_cents} 分")
        order["refunded_cents"] += refund_cents
        order["version"] += 1
        net_cents = order["paid_cents"] - order["refunded_cents"]
        # Proportional cumulative reversal avoids rounding drift on partial -> full refunds.
        target_pts_rev = order["points_awarded"] if net_cents == 0 else (order["refunded_cents"] // 100)
        target_grw_rev = order["growth_awarded"] if net_cents == 0 else (order["refunded_cents"] // 100)
        delta_pts = target_pts_rev - order["points_reversed"]
        delta_grw = target_grw_rev - order["growth_reversed"]
        order["points_reversed"] = target_pts_rev
        order["growth_reversed"] = target_grw_rev
        self._record_points(
            order["store_id"], order["customer_id"], f"refund:{refund_id}",
            -delta_pts, -delta_grw, "order.refunded",
        )
        return {
            "status": "applied",
            "order_id": order["order_id"],
            "refund_id": refund_id,
            "net_cents": net_cents,
            "reversed_points": delta_pts,
        }

    def apply_order_refunded(
        self,
        store_id: str,
        *,
        order_id: str,
        refund_id: str,
        refund_cents: int,
    ) -> dict[str, Any]:
        if refund_cents < 0:
            raise ValueError("退款金额不能为负")
        rkey = (store_id, refund_id)
        if rkey in self.seen_refunds:
            return {"status": "duplicate", "refund_id": refund_id}
        okey = (store_id, order_id)
        order = self.orders.get(okey)
        if not order:
            # Refund arrived before payment: park for reconciliation once payment lands.
            self.seen_refunds.add(rkey)
            self.pending_refunds.setdefault(okey, []).append({"refund_id": refund_id, "refund_cents": refund_cents})
            return {"status": "pending_reconciliation", "order_id": order_id, "refund_id": refund_id}
        result = self._settle_refund(order, refund_id, refund_cents)
        self.seen_refunds.add(rkey)
        return result

    def store_customers(self, store_id: str) -> list[dict[str, Any]]:
        return [c for (sid, _), c in self.customers.items() if sid == store_id]

    def customer_orders(self, store_id: str, customer_id: str) -> list[dict[str, Any]]:
        return [o for (sid, _), o in self.orders.items() if sid == store_id and o["customer_id"] == customer_id]

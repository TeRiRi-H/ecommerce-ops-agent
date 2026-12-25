"""Campaign revision state machine, exact cent margin checks, reservations, and simulated delivery."""
from __future__ import annotations

import threading
from typing import Any
from uuid import uuid4


def check_margin_cross_mult(
    *, price_cents: int, cost_cents: int, coupon_cents: int, fee_cents: int = 0, min_margin_pct: int = 25
) -> dict[str, Any]:
    """Use exact integer cross-multiplication when discounted revenue > 0 (no float drift)."""
    discounted_price = price_cents - coupon_cents
    if discounted_price <= 0:
        return {"ok": False, "reason": "折后单价非正，禁止发券", "discounted_cents": discounted_price, "profit_cents": None}
    profit = discounted_price - cost_cents - fee_cents
    # profit / discounted_price >= min_margin_pct / 100  <=>  profit * 100 >= min_margin_pct * discounted_price
    ok = profit * 100 >= min_margin_pct * discounted_price
    return {
        "ok": ok,
        "discounted_cents": discounted_price,
        "profit_cents": profit,
        "reason": "" if ok else f"毛利率低于 {min_margin_pct}%（折后 {discounted_price} 分，毛利 {profit} 分）",
    }


def compute_roi(attributed_profit_cents: int, extra_marketing_cost_cents: int) -> dict[str, Any]:
    """Return '不可计算' when denominator is zero; never invent a percentage."""
    if extra_marketing_cost_cents <= 0:
        return {"roi": None, "label": "不可计算"}
    net_gain = attributed_profit_cents - extra_marketing_cost_cents
    return {"roi": round(net_gain / extra_marketing_cost_cents, 4), "label": f"{net_gain / extra_marketing_cost_cents:.2f}x"}


class CampaignLedger:
    """Thread-safe simulated campaign ledger with integer cent reservations & idempotent coupons."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.campaigns: dict[str, dict[str, Any]] = {}
        self.store_budget_remaining: dict[str, int] = {}
        self.store_sku_remaining: dict[tuple[str, str], int] = {}
        self.sent_receipts: dict[tuple[str, int, str], dict[str, Any]] = {}
        self.frozen_receipts: set[tuple[str, int, str]] = set()
        self.attributed_orders: dict[tuple[str, str], dict[str, Any]] = {}

    def seed(self, store_id: str, sku: str, *, budget_cents: int, stock: int) -> None:
        self.store_budget_remaining[store_id] = int(budget_cents)
        self.store_sku_remaining[(store_id, sku)] = int(stock)

    def create_draft(
        self,
        store_id: str,
        *,
        name: str,
        sku: str,
        customer_ids: list[str],
        price_cents: int,
        cost_cents: int,
        coupon_cents: int,
        budget_cents: int,
        fee_cents: int = 0,
        min_margin_pct: int = 25,
        per_customer_limit: int = 1,
    ) -> dict[str, Any]:
        unique_ids = sorted(set(customer_ids))
        worst_discount = len(unique_ids) * per_customer_limit * coupon_cents
        worst_fee = len(unique_ids) * fee_cents
        margin = check_margin_cross_mult(
            price_cents=price_cents, cost_cents=cost_cents,
            coupon_cents=coupon_cents, fee_cents=fee_cents, min_margin_pct=min_margin_pct,
        )
        violations: list[str] = []
        if not margin["ok"]:
            violations.append(margin["reason"])
        if worst_discount + worst_fee > budget_cents:
            violations.append(f"最坏费用 {worst_discount + worst_fee} 分超过预算 {budget_cents} 分")
        avail_stock = self.store_sku_remaining.get((store_id, sku))
        if avail_stock is not None and len(unique_ids) * per_customer_limit > avail_stock:
            violations.append(f"名单需求 {len(unique_ids) * per_customer_limit} 件超过可售库存 {avail_stock} 件")

        cid = "cmp-" + uuid4().hex[:10]
        rec = {
            "campaign_id": cid,
            "store_id": store_id,
            "name": name,
            "sku": sku,
            "version": 1,
            "state": "draft",
            "customer_ids": unique_ids,
            "price_cents": price_cents,
            "cost_cents": cost_cents,
            "coupon_cents": coupon_cents,
            "fee_cents": fee_cents,
            "budget_cents": budget_cents,
            "worst_cost_cents": worst_discount + worst_fee,
            "per_customer_limit": per_customer_limit,
            "margin": margin,
            "violations": violations,
            "approver": "",
            "excluded_at_send": {},
        }
        self.campaigns[cid] = rec
        return dict(rec)

    def approve(self, store_id: str, campaign_id: str, *, approver: str, role: str) -> dict[str, Any]:
        if role not in ("reviewer", "admin"):
            raise PermissionError("仅业务主管可批准营销活动")
        with self._lock:
            cmp = self.campaigns.get(campaign_id)
            if not cmp or cmp["store_id"] != store_id:
                raise KeyError("活动不存在")
            if cmp["violations"]:
                raise ValueError("活动未通过校验，禁止批准：" + "；".join(cmp["violations"]))
            if cmp["state"] != "draft":
                raise RuntimeError(f"当前状态 {cmp['state']} 不可重复批准")
            sku_key = (store_id, cmp["sku"])
            need_qty = len(cmp["customer_ids"]) * cmp["per_customer_limit"]
            if self.store_budget_remaining.get(store_id, 0) < cmp["worst_cost_cents"]:
                raise RuntimeError("店铺剩余营销预算不足，预留失败")
            if sku_key in self.store_sku_remaining and self.store_sku_remaining[sku_key] < need_qty:
                raise RuntimeError("商品剩余可售库存不足，预留失败")
            self.store_budget_remaining[store_id] -= cmp["worst_cost_cents"]
            if sku_key in self.store_sku_remaining:
                self.store_sku_remaining[sku_key] -= need_qty
            cmp["state"] = "approved"
            cmp["approver"] = approver
            return dict(cmp)

    def send_simulated(
        self,
        store_id: str,
        campaign_id: str,
        *,
        opted_out: set[str] | None = None,
        repurchased: set[str] | None = None,
        freq_blocked: set[str] | None = None,
        unknown_receipt_ids: set[str] | None = None,
        simulated: bool = True,
    ) -> dict[str, Any]:
        opted_out = opted_out or set()
        repurchased = repurchased or set()
        freq_blocked = freq_blocked or set()
        unknown_receipt_ids = unknown_receipt_ids or set()
        with self._lock:
            cmp = self.campaigns.get(campaign_id)
            if not cmp or cmp["store_id"] != store_id:
                raise KeyError("活动不存在")
            if cmp["state"] not in ("approved", "simulated_sent"):
                raise RuntimeError("仅已批准活动可执行模拟发放")
            sent_new = 0
            skipped_dup = 0
            frozen_now = 0
            for cust_id in cmp["customer_ids"]:
                if cust_id in opted_out:
                    cmp["excluded_at_send"][cust_id] = "已退订"
                    continue
                if cust_id in repurchased:
                    cmp["excluded_at_send"][cust_id] = "触达前已复购"
                    continue
                if cust_id in freq_blocked:
                    cmp["excluded_at_send"][cust_id] = "触发频控暂停"
                    continue
                rkey = (campaign_id, cmp["version"], cust_id)
                if rkey in self.sent_receipts or rkey in self.frozen_receipts:
                    skipped_dup += 1
                    continue
                if cust_id in unknown_receipt_ids:
                    # Unknown receipt freezes retry to prevent double coupon issuance.
                    self.frozen_receipts.add(rkey)
                    frozen_now += 1
                    continue
                self.sent_receipts[rkey] = {
                    "campaign_id": campaign_id,
                    "version": cmp["version"],
                    "customer_id": cust_id,
                    "coupon_cents": cmp["coupon_cents"],
                    "simulated": simulated,
                    "external_sent": False,
                }
                sent_new += 1
            cmp["state"] = "simulated_sent"
            return {
                "campaign_id": campaign_id,
                "sent_new": sent_new,
                "skipped_duplicate": skipped_dup,
                "frozen_unknown": frozen_now,
                "excluded": dict(cmp["excluded_at_send"]),
                "external_sent_count": 0,
            }

    def report_attribution(
        self,
        campaign_id: str,
        *,
        delivered_count: int,
        conversions: dict[str, int],
        refunded_customers: set[str] | None = None,
        extra_marketing_cost_cents: int = 0,
    ) -> dict[str, Any]:
        refunded = refunded_customers or set()
        net_buyers = {cid for cid, cents in conversions.items() if cid not in refunded and cents > 0}
        profit_cents = sum(cents for cid, cents in conversions.items() if cid in net_buyers)
        conv_rate = round(len(net_buyers) / delivered_count, 4) if delivered_count > 0 else None
        roi_info = compute_roi(profit_cents, extra_marketing_cost_cents)
        return {
            "campaign_id": campaign_id,
            "delivered_count": delivered_count,
            "net_repurchasers": len(net_buyers),
            "conversion_rate": conv_rate,
            "attributed_profit_cents": profit_cents,
            "roi": roi_info["roi"],
            "roi_label": roi_info["label"],
        }

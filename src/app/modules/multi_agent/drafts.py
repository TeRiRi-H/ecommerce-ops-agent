"""Generate editable AI marketing & CRM drafts from authorized selected customers without writing ledgers."""
from __future__ import annotations

from typing import Any

from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService


def generate_customer_draft(
    ledger: CrmLedger,
    profiles: CrmProfileService,
    store_id: str,
    customer_ids: list[str],
    *,
    goal: str = "库存积压定向营销草案",
    as_of: str = "2026-12-25",
    nl_condition: str | None = None,
) -> dict[str, Any]:
    """Strictly verify all selected IDs belong to store_id; emit draft-only proposals."""
    if not customer_ids:
        raise ValueError("请至少选择 1 位客户")
    verified: list[dict[str, Any]] = []
    for cid in customer_ids:
        if (store_id, cid) not in ledger.customers:
            raise PermissionError(f"客户 {cid} 不属于当前授权店铺 {store_id}（越权拒绝）")
        verified.append(profiles.profile_360(store_id, cid, as_of=as_of))

    total_m = sum(p["rfm"]["monetary_cents"] for p in verified)
    opt_in_count = sum(1 for p in verified if p["marketing_opt_in"])
    names = "、".join(p["name"] for p in verified[:5])
    filter_tree = {
        "op": "and",
        "clauses": [
            {"field": "store_id", "eq": store_id},
            {"field": "marketing_opt_in", "eq": True},
            {"field": "customer_id", "in": sorted(customer_ids)},
        ],
    }
    return {
        "store_id": store_id,
        "goal": goal,
        "draft_only": True,
        "persisted": False,
        "coupon_receipts": 0,
        "selected_count": len(verified),
        "reachable_count": opt_in_count,
        "summary": f"已核验 {store_id} 内 {len(verified)} 位选中客户（可触达 {opt_in_count} 位），近 365 日净消费合计 ¥{total_m / 100:.2f}。",
        "nl_segment_condition": nl_condition or f"本店可触达客户且属于所选 {len(verified)} 人快照",
        "filter_tree": filter_tree,
        "recommended_tags": ["ai_suggested:高潜力召回", "ai_suggested:待复核偏好"],
        "followup_memo": f"建议优先联系 {names}，核实近期偏好与退订状态后再申请主管审批。",
        "sku_picks": ["P102", "P103"],
        "copy_draft": f"【草案 · 未发送】您好，为您匹配本店应季热销款与会员专属礼遇，点击核实库存与券面条件（目标：{goal}）。",
    }

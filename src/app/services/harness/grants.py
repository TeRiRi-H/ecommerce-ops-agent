"""One grant covers exactly one immutable version, in integer CNY cents."""
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Grant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skus: list[str] = Field(min_length=1, max_length=200)
    max_units_per_sku: int = Field(strict=True, ge=1, le=999999)
    max_amount_cents: int = Field(strict=True, ge=1, le=10**12)
    currency: Literal["CNY"]
    action: Literal["submit"]
    expires_at: datetime


def evaluate(terms, lines, spent, *, actor, version, revoked=False, now=None):
    now = now or datetime.now(timezone.utc)
    expiry = datetime.fromisoformat(terms["expires_at"].replace("Z","+00:00"))
    if revoked or not expiry.tzinfo or expiry<=now:
        return "授权已撤销或过期",0
    if actor!=terms["actor"] or version!=terms["version"] or terms["action"]!="submit":
        return "授权主体或版本已变化",0
    units, amount = {},0
    for sku, qty, price in lines:
        if not isinstance(qty,int) or qty<0 or not isinstance(price,int) or price<=0:
            return "缺少有效采购报价或数量",0
        units[sku] = units.get(sku,0)+qty
        amount += qty*price
    if set(units)!=set(terms["skus"]) or not amount or terms["currency"]!="CNY":
        return "商品范围或币种不一致",0
    for sku,qty in units.items():
        if qty>terms["max_units_per_sku"]:
            return f"{sku} 共 {qty} 件，超过上限 {terms['max_units_per_sku']} 件",0
    excess = amount+spent-terms["max_amount_cents"]
    if excess>0:
        return f"累计 {amount+spent} 分，超过上限 {terms['max_amount_cents']} 分，超出 {excess} 分",0
    return "",amount

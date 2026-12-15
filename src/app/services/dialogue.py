"""Typed dialogue state. No SQL, previous results, user-provided store permissions or keys."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Channel = Literal["全店", "微信小程序", "天猫旗舰", "抖音小店"]
Topic = Literal["sales", "channels", "products", "members", "diagnose", "inventory", "daily"]
CHANNELS = {"抖音": "抖音小店", "微信": "微信小程序", "天猫": "天猫旗舰"}
LABELS = {
    "sales": "成交概览", "channels": "渠道占比", "products": "热销商品",
    "members": "会员分层", "diagnose": "GMV 诊断", "inventory": "补货排查", "daily": "经营日报",
}
PERIODS = ["今天", "昨天", "近7天", "近30天"]
PERIOD_RE = r"^(今天|昨天|近([1-9]|[12][0-9]|30)天)$"


class Context(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    store_id: str = Field(pattern=r"^store_\d{3}$")
    topic: Topic | None = None
    period: str | None = Field(default=None, pattern=PERIOD_RE)
    channel: Channel = "全店"
    pending: Literal["period", "channel", "topic"] | None = None
    stock_review: bool = False


QUESTIONS = {
    "period": ("想看哪个时间段？", PERIODS),
    "channel": ("想具体看哪个渠道？", list(CHANNELS.values()) + ["全店"]),
    "topic": ("想先了解哪项经营数据？", ["成交概览", "渠道占比", "热销商品", "补货排查"]),
}


def resolve(question: str, store_id: str, previous: Context | None) -> tuple[Context, list[str]]:
    """Resolve explicit slot overrides and short follow-ups; ask instead of widening scope."""
    text = re.sub(r"\s+", "", question.lower())
    if previous is None or previous.store_id != store_id:
        previous = Context(store_id=store_id)
    topics = []
    if any(k in text for k in ("日报", "经营报告")):
        topics.append("daily")
    else:
        if any(k in text for k in ("波动", "归因", "为什么", "下降", "增长", "量价", "环比", "诊断", "上涨")):
            topics.append("diagnose")
        elif any(k in text for k in ("各渠道", "渠道占比", "分渠道", "渠道分布", "渠道对比")):
            topics.append("channels")
        elif any(k in text for k in ("热销", "畅销", "商品排行", "卖得最好", "top")):
            topics.append("products")
        elif any(k in text for k in ("会员", "新客", "复购", "vip")):
            topics.append("members")
        elif any(k in text for k in ("成交", "gmv", "营业额", "销售额", "订单", "退款", "客单价", "收入", "卖了", "实付", "支付", "几单", "销售情况")):
            topics.append("sales")
        if "diagnose" in topics and any(k in text for k in ("热销", "畅销", "商品排行")):
            topics.append("products")
        if any(k in text for k in ("库存", "补货", "预警", "缺货")):
            topics.append("inventory")

    names = [value for key, value in CHANNELS.items() if key in text]
    periods = []
    if re.search("今天|今日", text):
        periods.append("今天")
    if re.search("昨天|昨日", text):
        periods.append("昨天")
    for n in re.findall(r"(\d+)[日天]", text.replace("七天", "7天").replace("一周", "7天")):
        periods.append(f"近{int(n)}天")
    follow = previous.pending is not None or not topics or any(
        k in text for k in ("那", "呢", "再看", "改成", "换成", "其中", "只看", "该渠道", "它", "继续")
    )
    if not topics and previous.topic and follow and (names or periods or "全店" in text or previous.pending):
        topics = [previous.topic]
    topic = topics[0] if topics else None
    if topic == "products" and follow and previous.stock_review and "inventory" not in topics:
        topics.append("inventory")
    state = Context(store_id=store_id, topic=topic)
    state.stock_review = "products" in topics and "inventory" in topics
    if len(names) == 1:
        state.channel = names[0]
    elif follow and "全店" not in text and "所有渠道" not in text:
        state.channel = previous.channel
    if topic in ("channels", "inventory", "daily"):
        state.channel = "全店"
    if names and topic == "channels" and len(names) == 1 and not any(k in text for k in ("各渠道", "渠道占比")):
        state.topic = topics[0] = "sales"
        state.channel = names[0]

    invalid = len(set(periods)) > 1 or any(not re.fullmatch(PERIOD_RE, p) for p in periods)
    if re.search(r"上周|本周|上月|本月|前天|[0-9]月|[0-9]{4}[-年/]", text):
        invalid = True
    if not invalid and periods:
        state.period = periods[-1]
    elif not invalid and follow and previous.topic not in ("inventory", "diagnose", "daily"):
        state.period = previous.period
    if topic == "inventory":
        state.period = "近7天"
    elif topic == "diagnose":
        state.period = state.period or "近7天"
        invalid |= state.period != "近7天"
    elif topic == "daily":
        state.period = state.period or "今天"
        invalid |= state.period not in ("今天", "昨天")
    if len(names) > 1 or (any(word in text for word in ("那个渠道","这个渠道","该渠道")) and not names and state.channel == "全店"):
        state.pending = "channel"
    elif invalid or (topic and not state.period):
        state.pending = "period"
        state.period = None
    elif not topic and (re.fullmatch(r"(近|最近)?(今天|昨天|今日|昨日|[0-9]+天|抖音小店|天猫旗舰|微信小程序)[呢？?]*", text) or re.fullmatch(r"(帮我)?(查查|查一下|看看|分析一下|查)?(经营)?(数据|情况)?[?？]*", text)):
        state.pending = "topic"
    return state, topics


def clarify(state: Context) -> dict:
    label, choices = QUESTIONS[state.pending]
    if state.pending == "period" and state.topic == "diagnose":
        label, choices = "波动诊断需要比较两个相邻的七天。按近 7 天分析吗？", ["近7天"]
    if state.pending == "period" and state.topic == "daily":
        label, choices = "要生成哪一天的经营日报？", ["今天", "昨天"]
    return {"question": label, "choices": choices}

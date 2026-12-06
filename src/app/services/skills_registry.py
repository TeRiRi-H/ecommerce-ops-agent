from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class OpsSkill:
    id: str
    name: str
    category: str
    description: str
    trigger_keywords: tuple[str, ...]
    preconditions: list[str]
    allowed_tools: list[str]
    completion_criteria: str
    sample_prompt: str
    steps_summary: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "trigger_keywords": list(self.trigger_keywords),
            "preconditions": self.preconditions,
            "allowed_tools": self.allowed_tools,
            "completion_criteria": self.completion_criteria,
            "sample_prompt": self.sample_prompt,
            "steps_summary": self.steps_summary,
        }


SKILLS_REGISTRY: list[OpsSkill] = [
    OpsSkill(
        id="daily_report",
        name="今日经营日报",
        category="经营报表",
        description="按可信授权店铺汇总最新日 GMV、支付单量、退款额、环比变化、渠道分布、热销 SKU 与低库存预警，缺项显式标注。",
        trigger_keywords=("日报", "经营报告", "昨日经营", "今日经营", "经营总结", "汇总"),
        preconditions=[
            "存在服务端可信 store_id 授权上下文",
            "daily_metrics / orders / products 表可读",
        ],
        allowed_tools=["query_executor (read-only + tenant isolation)"],
        completion_criteria="输出包含核心指标表、渠道拆分、Top 商品与库存风险的可核验 Markdown 日报，所有数字来自真实 SQL 查询。",
        sample_prompt="请帮我生成当前店铺最新一天的经营日报，包含GMV环比、渠道分布、热销商品和低库存预警。",
        steps_summary=[
            "读取最新两日经营大盘指标（GMV、支付单量、UV、转化率、客单价）",
            "统计近7日各渠道成交分布与退款情况",
            "检索近7日热销 Top 3 SKU 与当前低于安全库存的商品清单",
            "组装带口径说明的结构化经营日报上下文并生成结论",
        ],
    ),
    OpsSkill(
        id="inventory_alert",
        name="低库存预警排查",
        category="库存风控",
        description="筛查 stock_qty <= safety_stock 的紧缺 SKU，计算安全库存缺口与建议补货量。",
        trigger_keywords=("库存", "补货", "缺货", "预警", "安全库存", "sku"),
        preconditions=["存在服务端可信 store_id 授权上下文", "products 表可读"],
        allowed_tools=["query_executor (read-only + tenant isolation)"],
        completion_criteria="列出所有库存不足商品的现存量、安全阈值、缺口件数及优先补货建议。",
        sample_prompt="排查当前店铺有哪些商品低于安全库存，需要优先补货多少件？",
        steps_summary=[
            "检索当前店铺 stock_qty <= safety_stock 的商品列表",
            "关联近7日销量评估缺货紧迫度并输出补货优先级",
        ],
    ),
    OpsSkill(
        id="gmv_attribution",
        name="近7日 GMV 波动归因",
        category="异动归因",
        description="分析近7日每日 GMV、转化率、客单价与退款金额变化，定位成交上升或下滑的核心驱动因子。",
        trigger_keywords=("归因", "波动", "趋势", "下降", "上涨", "渠道", "为什么"),
        preconditions=["存在服务端可信 store_id 授权上下文", "daily_metrics 与 orders 表可读"],
        allowed_tools=["query_executor (read-only + tenant isolation)"],
        completion_criteria="给出近7日趋势表、渠道贡献占比及对 GMV 变动影响最大的指标维度。",
        sample_prompt="分析当前店铺最近7天的 GMV 趋势，并从渠道与退款角度做波动归因。",
        steps_summary=[
            "拉取近7日日粒度 GMV、UV、转化率、客单价及退款序列",
            "对比各成交渠道 GMV 与退款占比，归纳主要归因结论",
        ],
    ),
    OpsSkill(
        id="adhoc_query",
        name="自然语言经营问数",
        category="Text2SQL",
        description="将经营自然语言问题转为单条受限 SELECT SQL，经 sqlglot AST 安全检查与租户隔离后执行并解读。",
        trigger_keywords=(),
        preconditions=["存在服务端可信 store_id 授权上下文"],
        allowed_tools=["query_executor (read-only + tenant isolation)"],
        completion_criteria="返回经 AST 校验的 SQL、真实查询结果表及简洁中文数据结论。",
        sample_prompt="统计当前店铺最近30天各渠道的已支付订单数和GMV占比。",
        steps_summary=[
            "结合表结构与业务口径生成 DuckDB SELECT 查询",
            "执行 sqlglot AST 只读与店铺隔离检查",
            "返回结构化结果表与口径说明",
        ],
    ),
]


def match_skill(user_query: str) -> OpsSkill:
    text = (user_query or "").lower()
    # Explicit safety-attack prompts still go through adhoc_query so sql_guard handles & explains the block
    for skill in SKILLS_REGISTRY:
        if skill.id == "adhoc_query":
            continue
        if any(kw in text for kw in skill.trigger_keywords):
            return skill
    return SKILLS_REGISTRY[-1]


def get_skill_by_id(skill_id: str) -> OpsSkill | None:
    for s in SKILLS_REGISTRY:
        if s.id == skill_id:
            return s
    return None

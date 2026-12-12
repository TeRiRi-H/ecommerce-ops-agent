from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

import duckdb

BASE_DIR = Path(__file__).resolve().parents[3]
DEFAULT_DUCKDB_PATH = BASE_DIR / "data" / "ecommerce_sandbox.duckdb"

STORES: list[dict[str, str]] = [
    {
        "store_id": "store_001",
        "store_name": "沪上潮品旗舰店",
        "region": "华东",
        "category": "潮流服饰",
        "owner_role": "旗舰店运营负责人",
        "description": "主营联名卫衣、机能风外套与配饰，客单价较高，重点关注复购与爆款库存。",
    },
    {
        "store_id": "store_002",
        "store_name": "杭城轻食优选店",
        "region": "华东",
        "category": "健康轻食",
        "owner_role": "生鲜快消运营主管",
        "description": "主营低脂代餐、冷萃咖啡与坚果礼盒，订单高频，对安全库存周转敏感。",
    },
    {
        "store_id": "store_003",
        "store_name": "羊城家居折扣店",
        "region": "华南",
        "category": "日用百货",
        "owner_role": "渠道特卖店长",
        "description": "主营收纳好物、香薰与小家电，抖音小店流量占比高，需关注退款率。",
    },
]

SCHEMA_METADATA: list[dict[str, Any]] = [
    {
        "table_name": "stores",
        "display_name": "店铺基础表",
        "description": "记录平台授权店铺基础信息；所有隔离查询均以服务端可信 store_id 为准。",
        "columns": [
            {"name": "store_id", "type": "VARCHAR", "label": "店铺ID", "note": "租户隔离主键，如 store_001"},
            {"name": "store_name", "type": "VARCHAR", "label": "店铺名称", "note": "展示名称"},
            {"name": "region", "type": "VARCHAR", "label": "所属大区", "note": "华东/华南"},
            {"name": "category", "type": "VARCHAR", "label": "主营类目", "note": "潮流服饰/健康轻食/日用百货"},
            {"name": "status", "type": "VARCHAR", "label": "营业状态", "note": "active 营业中"},
        ],
    },
    {
        "table_name": "products",
        "display_name": "商品与库存表",
        "description": "记录各店铺 SKU 价格、成本与实时库存；stock_qty <= safety_stock 触发低库存预警。",
        "columns": [
            {"name": "product_id", "type": "VARCHAR", "label": "商品ID", "note": "SKU 唯一编码"},
            {"name": "store_id", "type": "VARCHAR", "label": "店铺ID", "note": "归属店铺"},
            {"name": "sku_name", "type": "VARCHAR", "label": "商品名称", "note": "SKU 中文名"},
            {"name": "category", "type": "VARCHAR", "label": "商品分类", "note": "二级品类"},
            {"name": "unit_price", "type": "DOUBLE", "label": "零售价(元)", "note": "当前售卖单价"},
            {"name": "cost_price", "type": "DOUBLE", "label": "成本价(元)", "note": "采购/生产成本"},
            {"name": "stock_qty", "type": "INTEGER", "label": "当前库存", "note": "可用现货件数"},
            {"name": "safety_stock", "type": "INTEGER", "label": "安全库存阈值", "note": "低于等于此值需补货"},
        ],
    },
    {
        "table_name": "orders",
        "display_name": "订单主表",
        "description": "近30天全渠道交易订单明细；GMV 口径仅统计 status='paid' 的实付订单。",
        "columns": [
            {"name": "order_id", "type": "VARCHAR", "label": "订单号", "note": "唯一订单标识"},
            {"name": "store_id", "type": "VARCHAR", "label": "店铺ID", "note": "归属店铺"},
            {"name": "order_date", "type": "DATE", "label": "下单日期", "note": "按自然日聚合"},
            {"name": "channel", "type": "VARCHAR", "label": "成交渠道", "note": "微信小程序/抖音小店/天猫旗舰"},
            {"name": "status", "type": "VARCHAR", "label": "订单状态", "note": "paid 已支付 / refunded 已退款 / cancelled 已取消"},
            {"name": "total_amount", "type": "DOUBLE", "label": "订单金额(元)", "note": "订单应付实付金额"},
            {"name": "buyer_tier", "type": "VARCHAR", "label": "会员等级", "note": "新客/复购会员/VIP"},
        ],
    },
    {
        "table_name": "order_items",
        "display_name": "订单商品明细表",
        "description": "订单行项目，关联 orders 与 products 用于统计热销 SKU 销量与销售额。",
        "columns": [
            {"name": "item_id", "type": "VARCHAR", "label": "明细ID", "note": "行主键"},
            {"name": "order_id", "type": "VARCHAR", "label": "订单号", "note": "关联 orders.order_id"},
            {"name": "store_id", "type": "VARCHAR", "label": "店铺ID", "note": "冗余店铺边界列"},
            {"name": "product_id", "type": "VARCHAR", "label": "商品ID", "note": "关联 products.product_id"},
            {"name": "qty", "type": "INTEGER", "label": "购买件数", "note": "单行数量"},
            {"name": "line_amount", "type": "DOUBLE", "label": "行金额(元)", "note": "qty * unit_price"},
        ],
    },
    {
        "table_name": "daily_metrics",
        "display_name": "日经营指标汇总表",
        "description": "按店铺与自然日汇总的经营核心指标；用于经营日报、环比分析与波动归因。",
        "columns": [
            {"name": "metric_date", "type": "DATE", "label": "统计日期", "note": "自然日"},
            {"name": "store_id", "type": "VARCHAR", "label": "店铺ID", "note": "归属店铺"},
            {"name": "gmv", "type": "DOUBLE", "label": "成交额GMV(元)", "note": "仅计入 paid 订单总额"},
            {"name": "paid_orders", "type": "INTEGER", "label": "支付订单数", "note": "status='paid' 计数"},
            {"name": "refund_amount", "type": "DOUBLE", "label": "退款金额(元)", "note": "status='refunded' 金额"},
            {"name": "uv", "type": "INTEGER", "label": "访客数UV", "note": "日独立访客"},
            {"name": "conversion_rate", "type": "DOUBLE", "label": "支付转化率", "note": "paid_orders / uv，小数表示"},
            {"name": "avg_order_value", "type": "DOUBLE", "label": "客单价(元)", "note": "gmv / paid_orders"},
        ],
    },
]

_STORE_PRODUCTS: dict[str, list[tuple[str, str, str, float, float, int, int]]] = {
    "store_001": [
        ("P101", "重磅落肩联名卫衣", "上装", 329.0, 118.0, 14, 30),
        ("P102", "防风立领机能冲锋衣", "外套", 599.0, 230.0, 42, 25),
        ("P103", "水洗做旧直筒工装裤", "下装", 279.0, 96.0, 9, 20),
        ("P104", "立体刺绣棒球帽", "配饰", 119.0, 32.0, 86, 30),
        ("P105", "廓形针织开衫", "上装", 359.0, 132.0, 18, 22),
        ("P106", "复古帆布斜挎包", "配饰", 189.0, 58.0, 64, 25),
    ],
    "store_002": [
        ("P201", "奇亚籽高蛋白代餐奶昔(10瓶)", "代餐", 128.0, 46.0, 18, 40),
        ("P202", "冻干阿拉比卡冷萃咖啡盒", "饮品", 89.0, 29.0, 95, 45),
        ("P203", "每日坚果轻享装(30袋)", "零食", 149.0, 62.0, 22, 35),
        ("P204", "0蔗糖黑巧燕麦脆", "早餐", 59.0, 21.0, 120, 40),
        ("P205", "海盐抹茶生巧礼盒", "零食", 98.0, 35.0, 11, 25),
        ("P206", "冷泡乌龙蜜桃茶包", "饮品", 49.0, 14.0, 150, 30),
    ],
    "store_003": [
        ("P301", "可折叠防尘衣物收纳箱(3只装)", "收纳", 79.0, 28.0, 16, 40),
        ("P302", "雪松白茶无火香薰礼盒", "香氛", 109.0, 34.0, 74, 30),
        ("P303", "无线手持桌面吸尘器", "小家电", 169.0, 72.0, 8, 20),
        ("P304", "硅藻土速干浴室地垫", "卫浴", 59.0, 19.0, 92, 30),
        ("P305", "双层隔热玻璃咖啡杯(2只)", "餐厨", 68.0, 22.0, 53, 25),
        ("P306", "免打孔磁吸牙刷置物架", "卫浴", 45.0, 13.0, 19, 25),
    ],
}


def get_store_by_id(store_id: str) -> dict[str, str] | None:
    for store in STORES:
        if store["store_id"] == store_id:
            return store
    return None


def get_schema_xml(store_id: str | None = None) -> str:
    root = ET.Element("tables_schema")
    if store_id:
        root.set("trusted_store_scope", store_id)
    for table in SCHEMA_METADATA:
        t_el = ET.SubElement(
            root,
            "table",
            {"name": table["table_name"], "description": table["description"]},
        )
        for col in table["columns"]:
            ET.SubElement(
                t_el,
                "column",
                {
                    "name": col["name"],
                    "data_type": col["type"],
                    "business_note": f"{col['label']}：{col['note']}",
                },
            )
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    return ET.tostring(root, encoding="unicode")


def _deterministic_rng(seed_key: str) -> random.Random:
    digest = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _ensure_tables_exist(conn: duckdb.DuckDBPyConnection) -> bool:
    existing = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
    required = {"stores", "products", "orders", "order_items", "daily_metrics"}
    return required.issubset(existing)


def init_ecommerce_sandbox(
    db_path: Path | str | None = None,
    force_reset: bool = False,
    *, as_of: date | None = None,
) -> duckdb.DuckDBPyConnection:
    """Initialize the anonymized multi-store DuckDB sandbox and return a connection."""
    target = Path(db_path) if db_path else DEFAULT_DUCKDB_PATH
    if str(target) != ":memory:":
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(target))

    if not force_reset and _ensure_tables_exist(conn):
        return conn

    conn.execute("BEGIN TRANSACTION;")
    conn.execute("DROP TABLE IF EXISTS order_items;")
    conn.execute("DROP TABLE IF EXISTS orders;")
    conn.execute("DROP TABLE IF EXISTS daily_metrics;")
    conn.execute("DROP TABLE IF EXISTS products;")
    conn.execute("DROP TABLE IF EXISTS stores;")

    conn.execute(
        """
        CREATE TABLE stores (
            store_id VARCHAR PRIMARY KEY,
            store_name VARCHAR NOT NULL,
            region VARCHAR NOT NULL,
            category VARCHAR NOT NULL,
            status VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE products (
            product_id VARCHAR PRIMARY KEY,
            store_id VARCHAR NOT NULL,
            sku_name VARCHAR NOT NULL,
            category VARCHAR NOT NULL,
            unit_price DOUBLE NOT NULL,
            cost_price DOUBLE NOT NULL,
            stock_qty INTEGER NOT NULL,
            safety_stock INTEGER NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE orders (
            order_id VARCHAR PRIMARY KEY,
            store_id VARCHAR NOT NULL,
            order_date DATE NOT NULL,
            channel VARCHAR NOT NULL,
            status VARCHAR NOT NULL,
            total_amount DOUBLE NOT NULL,
            buyer_tier VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE order_items (
            item_id VARCHAR PRIMARY KEY,
            order_id VARCHAR NOT NULL,
            store_id VARCHAR NOT NULL,
            product_id VARCHAR NOT NULL,
            qty INTEGER NOT NULL,
            line_amount DOUBLE NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE daily_metrics (
            metric_date DATE NOT NULL,
            store_id VARCHAR NOT NULL,
            gmv DOUBLE NOT NULL,
            paid_orders INTEGER NOT NULL,
            refund_amount DOUBLE NOT NULL,
            uv INTEGER NOT NULL,
            conversion_rate DOUBLE NOT NULL,
            avg_order_value DOUBLE NOT NULL,
            PRIMARY KEY (metric_date, store_id)
        );
        """
    )

    conn.executemany(
        "INSERT INTO stores VALUES (?, ?, ?, ?, ?)",
        [(s["store_id"], s["store_name"], s["region"], s["category"], "active") for s in STORES],
    )

    product_rows: list[tuple[Any, ...]] = []
    for store_id, items in _STORE_PRODUCTS.items():
        for pid, name, cat, price, cost, stock, safety in items:
            product_rows.append((pid, store_id, name, cat, price, cost, stock, safety))
    conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?, ?, ?, ?)", product_rows)

    # Anchor dates to a fixed rolling 30-day window relative to today so demos always look fresh.
    today = as_of or date.today()
    start_day = today - timedelta(days=29)

    order_rows: list[tuple[Any, ...]] = []
    item_rows: list[tuple[Any, ...]] = []
    daily_rows: list[tuple[Any, ...]] = []

    channel_weights_by_store = {
        "store_001": [("微信小程序", 0.44), ("天猫旗舰", 0.36), ("抖音小店", 0.20)],
        "store_002": [("微信小程序", 0.52), ("抖音小店", 0.30), ("天猫旗舰", 0.18)],
        "store_003": [("抖音小店", 0.50), ("微信小程序", 0.30), ("天猫旗舰", 0.20)],
    }
    base_orders_by_store = {
        "store_001": 24,
        "store_002": 32,
        "store_003": 28,
    }

    order_seq = 10001
    item_seq = 50001

    for store in STORES:
        sid = store["store_id"]
        rng = _deterministic_rng(f"xingfan-seed-{sid}")
        skus = _STORE_PRODUCTS[sid]
        channels = [c for c, _ in channel_weights_by_store[sid]]
        c_weights = [w for _, w in channel_weights_by_store[sid]]

        for day_offset in range(30):
            cur_day = start_day + timedelta(days=day_offset)
            # Create realistic weekend boost + slight latest-day anomaly for report storytelling
            weekend_factor = 1.18 if cur_day.weekday() >= 5 else 1.0
            trend_factor = 1.0
            refund_prob = 0.06
            if sid == "store_001" and day_offset == 29:
                trend_factor = 1.24  # Latest day campaign uplift
                refund_prob = 0.05
            elif sid == "store_001" and day_offset == 28:
                trend_factor = 0.94
            elif sid == "store_002" and day_offset == 29:
                trend_factor = 0.86  # Slight dip to make attribution interesting
                refund_prob = 0.09
            elif sid == "store_003" and day_offset == 29:
                trend_factor = 1.12
                refund_prob = 0.11

            n_orders = max(
                10,
                int(round(base_orders_by_store[sid] * weekend_factor * trend_factor + rng.randint(-3, 3))),
            )

            day_gmv = 0.0
            day_paid = 0
            day_refund = 0.0

            for _ in range(n_orders):
                order_id = f"ORD-{sid[-3:]}-{order_seq}"
                order_seq += 1
                channel = rng.choices(channels, weights=c_weights, k=1)[0]
                roll = rng.random()
                if roll < refund_prob:
                    status = "refunded"
                elif roll < refund_prob + 0.04:
                    status = "cancelled"
                else:
                    status = "paid"
                buyer_tier = rng.choices(["新客", "复购会员", "VIP"], weights=[0.42, 0.43, 0.15], k=1)[0]

                # Pick 1-2 line items
                n_lines = 1 if rng.random() < 0.68 else 2
                picked_skus = rng.sample(skus, k=n_lines)
                order_total = 0.0
                for sku in picked_skus:
                    pid, _, _, unit_price, _, _, _ = sku
                    qty = 1 if rng.random() < 0.78 else 2
                    line_amt = round(unit_price * qty, 2)
                    order_total += line_amt
                    item_rows.append((f"ITM-{item_seq}", order_id, sid, pid, qty, line_amt))
                    item_seq += 1

                order_total = round(order_total, 2)
                order_rows.append((order_id, sid, cur_day, channel, status, order_total, buyer_tier))

                if status == "paid":
                    day_gmv += order_total
                    day_paid += 1
                elif status == "refunded":
                    day_refund += order_total

            day_gmv = round(day_gmv, 2)
            day_refund = round(day_refund, 2)
            conv_rate = round(rng.uniform(0.032, 0.056), 4)
            uv = max(day_paid + 50, int(round(day_paid / conv_rate)))
            aov = round(day_gmv / day_paid, 2) if day_paid else 0.0

            daily_rows.append((cur_day, sid, day_gmv, day_paid, day_refund, uv, conv_rate, aov))

    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)", order_rows)
    conn.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?, ?)", item_rows)
    conn.executemany("INSERT INTO daily_metrics VALUES (?, ?, ?, ?, ?, ?, ?, ?)", daily_rows)
    conn.execute("COMMIT;")

    return conn


def fetch_schema_with_counts(
    conn: duckdb.DuckDBPyConnection,
    store_id: str,
) -> list[dict[str, Any]]:
    """Return schema metadata annotated with row counts visible under the trusted store_id."""
    result: list[dict[str, Any]] = []
    for tbl in SCHEMA_METADATA:
        t_name = tbl["table_name"]
        try:
            row = conn.execute(
                f'SELECT COUNT(*) FROM "{t_name}" WHERE store_id = ?',
                [store_id],
            ).fetchone()
            row_count = int(row[0]) if row else 0
        except Exception:
            row_count = 0
        result.append(
            {
                **tbl,
                "row_count": row_count,
            }
        )
    return result

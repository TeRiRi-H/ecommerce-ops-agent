"""Quantities are pieces. Never infer zero from missing supply data."""
from datetime import date, timedelta

from app.services.tools import erp


def calculate(row, terms, day, days=7):
    start = date.fromisoformat(day)
    end = start + timedelta(days=days)
    sales, stock = row["七日销量"], row["当前库存"]
    demand = (sales*days+6)//7
    data = {"sku":row["商品ID"], "name":row["商品名称"], "stock":stock,
            "safety":row["安全阈值"], "sales":sales, "forecast":demand,
            "cover":round(stock*7/sales,1) if sales else None, "incoming":None,
            "price":None,"suggested":None,"net":None,"risk":None,"excluded":[]}
    if not terms:
        return {**data,"gap":"缺少供应商条款及在途清单"}
    pack, minimum = terms["pack"], terms["minimum"]
    data.update(pack=pack,minimum=minimum,lead=terms["lead"],supplier=terms["supplier"])
    total, dates = 0, []
    for line in terms["lines"]:
        remaining = line["ordered"]-line["received"]-line["cancelled"]
        if remaining <= 0:
            continue
        eta = date.fromisoformat(line["eta"]) if line["eta"] else None
        reason = ("日期未知" if not eta else "逾期" if eta < start else "期外" if eta > end else
                  "未确认" if line["status"] != "confirmed" else "")
        if reason:
            data["excluded"].append({"order":line["order"],"qty":remaining,"reason":reason})
        else:
            dates.append((eta-start).days)
            total += remaining
    if not terms["complete"]:
        return {**data,"gap":"在途清单不完整，请确认来源和数量"}
    earliest = min(dates,default=terms["lead"])
    net = max(0, max(0,row["安全阈值"]-stock)+demand-total)
    boxes = (max(net,minimum)+pack-1)//pack if net else 0
    data.update(incoming=total,net=net,boxes=boxes,suggested=boxes*pack,
                arrival=earliest, risk=bool(sales and stock*7 < earliest*sales),
                arrival_source="在途" if dates else "供应商交期")
    if (terms["price"] and terms["unit"]=="件" and terms["currency"]=="CNY"
            and terms["effective"]<=day<=terms["until"]):
        data.update(price=terms["price"],until=terms["until"])
    return data


def quote(rows, source, days=7):
    meta = {k:source[k] for k in ("version","source","as_of")}
    meta.update(days=days,items={})
    skus = [r["商品ID"] for r in rows]
    if any(r["数据日期"] != source["as_of"] for r in rows):
        meta["gap"] = "采购批次与库存日期不一致，请核对 " + "、".join(skus)
        return meta
    try:
        values = erp.read(source,skus)
    except ConnectionError as exc:
        return {**meta,"gap":str(exc)}
    for row in rows:
        sku = row["商品ID"]
        meta["items"][sku] = calculate(row,values.get(sku),source["as_of"],days)
    return meta


def stock_rows(conn, store):
    from fastapi import HTTPException
    from app.services.diagnosis import INVENTORY_SQL
    from app.services.sql_guard import execute_guarded_duckdb_query
    with conn.cursor() as cur:
        result = execute_guarded_duckdb_query(cur, INVENTORY_SQL, store)
    if not result["ok"]:
        raise HTTPException(503,"库存暂不可用")
    return result["rows"]

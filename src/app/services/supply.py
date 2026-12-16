"""Single supplier per SKU and a complete, immutable business-day batch."""
import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.services import full
from app.services.ecommerce_seed import _STORE_PRODUCTS
from app.services.tools.erp import sandbox

COLUMNS = ("store as_of sku supplier pack minimum lead effective price currency unit until "
           "complete order line ordered received cancelled eta status").split()


def template(store):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for sku, item in sandbox(store, date.today().isoformat())["items"].items():
        row = {"store":store,"as_of":date.today(),"sku":sku,**item,"complete":1,
               **(item["lines"] or [{}])[0]}
        writer.writerow([row.get(k,"") for k in COLUMNS])
    return out.getvalue()


def matrix(content, filename):
    if filename.lower().endswith(".csv"):
        yield from csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True)
        return
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("仅接受 CSV 或 XLSX")
    import openpyxl
    import defusedxml  # noqa: F401
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        if sum(i.file_size for i in z.infolist()) > 8_000_000 or len(z.infolist()) > 200:
            raise ValueError("工作簿过大")
    book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, keep_links=False)
    try:
        if len(book.sheetnames) != 1:
            raise ValueError("请只保留一张工作表")
        for row in book.active.iter_rows(max_col=65, values_only=True):
            yield ["" if x is None else x.date().isoformat() if isinstance(x, datetime) else str(x) for x in row]
    finally:
        book.close()


def number(raw, minimum=0):
    if not re.fullmatch(r"\d{1,8}", raw) or int(raw) < minimum:
        raise ValueError("请检查数量、分价、箱规或交货天数")
    return int(raw)


def parse(content, filename, store, mapping, today):
    records = matrix(content, filename)
    headers = [h.strip() for h in next(records)]
    if len(headers)>65 or len(set(filter(None, headers))) != len(list(filter(None, headers))):
        raise ValueError("表头重复或过长")
    names = [mapping.get(col, col) for col in COLUMNS]
    missing = [n for n in names if n not in headers or not n]
    if missing or len(set(names)) != len(names):
        raise ValueError("请检查列映射 " + ", ".join(missing))
    indexes = [headers.index(n) for n in names]
    known = {r[0] for r in _STORE_PRODUCTS[store]}
    items, seen, errors = {}, set(), []
    for i, row in enumerate(records, 2):
        if i > 1001 or len(row)>65:
            raise ValueError("最多 1000 行、65 列")
        if not any(row):
            continue
        try:
            if len(row) <= max(indexes):
                raise ValueError("缺少列")
            r = dict(zip(COLUMNS, [row[n].strip() for n in indexes]))
            sku = r["sku"]
            if r["store"] != store or sku not in known:
                raise ValueError("店铺或 SKU 不匹配")
            if r["as_of"] != today or not r["supplier"] or r["complete"] not in ("0","1"):
                raise ValueError("请提供当天批次、供应商和完整标志")
            if date.fromisoformat(r["effective"]) > date.fromisoformat(today):
                raise ValueError("条款尚未生效")
            if r["price"] and (r["currency"]!="CNY" or r["unit"]!="件"
                               or date.fromisoformat(r["until"]) < date.fromisoformat(today)):
                raise ValueError("报价过期或单位不符")
            info = {k:r[k] for k in ("supplier","currency","unit","until","effective")}
            info.update({k:number(r[k],1) for k in ("pack","minimum","lead")})
            info.update(price=number(r["price"],1) if r["price"] else None, complete=r["complete"]=="1")
            item = items.setdefault(sku, {**info, "lines":[]})
            if any(item[k]!=v for k,v in info.items()):
                raise ValueError("同一 SKU 供应商或条款冲突")
            if not any(r[k] for k in COLUMNS[13:]):
                continue
            key = r["order"], r["line"]
            if not all(key) or key in seen:
                raise ValueError("采购单号及行号缺失或重复")
            seen.add(key)
            line = {k:r[k] for k in ("order","line","eta","status")}
            line.update({k:number(r[k]) for k in ("ordered","received","cancelled")})
            remaining = line["ordered"] - line["received"] - line["cancelled"]
            if remaining < 0 or line["status"] not in ("confirmed","unconfirmed","closed") or (
                    line["status"]=="closed" and remaining):
                raise ValueError("已收、取消、订购量或状态矛盾")
            if line["eta"]:
                date.fromisoformat(line["eta"])
            item["lines"].append(line)
        except ValueError as exc:
            errors.append({"row":i, "error":str(exc)[:120]})
    if not items and not errors:
        raise ValueError("空批次")
    for item in items.values():
        item["lines"].sort(key=lambda x:(x["order"],x["line"]))
    data = {"store":store,"as_of":today,"items":items,"source":"import"}
    version = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {**data,"version":version},errors


def current(db, store, day, lock=False):
    if lock:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,12))", (full.space()+store,))
    row = db.execute("""SELECT b.payload FROM supply_current c JOIN supply_batches b
        USING(space,store_id,version) WHERE space=%s AND store_id=%s""", (full.space(),store)).fetchone()
    return row["payload"] if row else sandbox(store, day)


def preview(db, user, data):
    store = data["store"]
    previous = current(db, store, data["as_of"])
    db.execute("INSERT INTO supply_batches(space,store_id,version,payload,uploaded_by) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
               (full.space(),store,data["version"],Jsonb(data),user.name))
    return {**data, "previous":previous["version"],
            "changed":[k for k in sorted(previous["items"].keys() | data["items"].keys())
                       if previous["items"].get(k) != data["items"].get(k)]}


def activate(db, store, user, version, previous):
    today = date.today().isoformat()
    active = current(db, store, today, True)
    if active["version"] != previous and active["version"] != version:
        raise HTTPException(409,"活动批次已变化，请重新预览")
    row = db.execute("SELECT payload FROM supply_batches WHERE space=%s AND store_id=%s AND version=%s",
                     (full.space(),store,version)).fetchone()
    if not row or row["payload"]["as_of"] != today:
        raise HTTPException(409, "批次不存在或已过期")
    db.execute("""INSERT INTO supply_current VALUES(%s,%s,%s,%s) ON CONFLICT(space,store_id)
        DO UPDATE SET version=excluded.version,actor=excluded.actor""", (full.space(),store,version,user.name))
    return {"version":version}

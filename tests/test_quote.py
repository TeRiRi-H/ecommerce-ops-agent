from app.services.planning.quote import calculate
from app.services.tools.erp import sandbox

DAY = "2026-12-16"
ROW = {"商品ID":"P103","商品名称":"工装裤","安全阈值":20,"当前库存":9,"七日销量":50}


def test_pack_coverage_and_unknown():
    item = sandbox("store_001",DAY)["items"]["P103"]
    q = calculate(ROW,item,DAY)
    assert [q[k] for k in ("incoming","net","suggested","boxes","cover","arrival","risk")] == [8,53,60,5,1.3,3,True]
    assert calculate(ROW,None,DAY)["incoming"] is None
    assert calculate(ROW,dict(item,complete=False),DAY)["suggested"] is None
    assert calculate(ROW,dict(item,lines=[]),DAY)["incoming"]==0
    assert calculate(dict(ROW,七日销量=0),item,DAY)["cover"] is None
    assert calculate(dict(ROW,七日销量=0,当前库存=20),item,DAY)["suggested"]==0
    assert calculate(ROW,dict(item,minimum=71),DAY)["suggested"]==72
    for day in ["2026-12-15","2026-12-25",""]:
        q=calculate(ROW,dict(item,lines=[dict(item["lines"][0],eta=day)]),DAY)
        assert q["incoming"]==0 and len(q["excluded"])==1

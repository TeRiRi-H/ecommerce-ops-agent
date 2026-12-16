from datetime import datetime, timezone, timedelta

from app.services.harness.grants import evaluate

NOW = datetime.now(timezone.utc)
TERMS = dict(actor="alice",version=1,action="submit",currency="CNY",skus=["P103"],
             max_units_per_sku=60,max_amount_cents=300000,expires_at=(NOW+timedelta(hours=1)).isoformat())


def test_quantity_price_duplicates_and_revocation():
    def check(lines, spent=0, terms=TERMS, **kw):
        return evaluate(terms,lines,spent,actor="alice",version=kw.get("version",1),
                        revoked=kw.get("revoked",False),now=kw.get("now",NOW))
    lines = [("P103",60,5000)]
    assert check(lines)==("",300000)
    assert "60 分" in check([("P103",60,5001)])[0]
    assert check(lines,spent=1)[0]
    assert check(lines,terms=dict(TERMS,max_units_per_sku=55))[0]
    assert check([("P103",31,5000)]*2)[0]
    assert check([("P103",60,None)])[0]
    assert check(lines,revoked=True)[0] and check(lines,version=2)[0]
    assert check(lines,now=NOW+timedelta(days=1))[0]


def test_consent_never_inferred_from_goal():
    from app.api.routers.tasks import Create
    from app.services.task_store import specification
    for mode in ("read_only","collaborative","authorized"):
        spec = specification(Create(store_id="store_001",mode=mode,skus=["P103"],
            goal="查库存，生成补货草稿直接送审",requested_actions=["investigate","create_draft","submit"]))
        assert spec["draft"] == (mode!="read_only") and "grant_id" not in spec

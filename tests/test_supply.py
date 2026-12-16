import csv
import io
from datetime import date

import openpyxl

from app.services import full, supply
from app.services.tools import erp


def test_import_and_pin(full_client, monkeypatch):
    client, auth = full_client
    root = "/api/supply/store_001/"
    user = auth["operator"]
    assert client.get(root+"template",headers=auth["reviewer"]).status_code==403
    csv_data = client.get(root+"template",headers=user).content
    def preview(data,ext="csv"):
        return client.post(root+"preview",headers=user,files={"file":("batch."+ext,data)}).json()
    old = preview(csv_data)
    book = openpyxl.Workbook()
    rows = list(csv.reader(io.StringIO(csv_data.decode("utf-8-sig"))))
    for row in rows:
        book.active.append(row)
    stream = io.BytesIO()
    book.save(stream)
    assert preview(stream.getvalue(),"xlsx")["version"]==old["version"]
    def activate(v):
        return client.post(root+"activate",headers={**user,"Idempotency-Key":v["version"]},
            json={k:v[k] for k in ("version","previous")})
    assert activate(old).is_success and activate(old).is_success
    for a,b in [(b"P103",b"P999"),(b"store_001",b"store_002"),(b"16,5,3",b"16,15,3"),
                (date.today().isoformat().encode(),b"2020-01-01")]:
        assert preview(csv_data.replace(a,b))["errors"]
    assert preview(csv_data+csv_data.splitlines()[3])["errors"]
    with full.database() as db:
        pinned = supply.current(db,"store_001",date.today().isoformat())
    assert pinned["version"]==old["version"]
    assert activate(preview(csv_data.replace(b"16,5,3",b"16,6,3"))).is_success
    assert erp.read(pinned,["P103"])["P103"]["lines"][0]["received"]==5
    with full.database() as db:
        assert supply.current(db,"store_001",date.today().isoformat())["version"]!=old["version"]

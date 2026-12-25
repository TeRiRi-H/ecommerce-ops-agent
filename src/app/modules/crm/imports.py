"""CSV/XLSX customer batch preview and versioned activation reusing supply.matrix."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from app.modules.crm.ledger import CrmLedger
from app.services.supply import matrix

REQUIRED_COLUMNS = ("store", "channel", "external_id", "name", "opt_in")


class CustomerImportStore:
    """Two-step preview -> activate batch store; failed batches never replace active state."""

    def __init__(self, ledger: CrmLedger) -> None:
        self.ledger = ledger
        self.staged: dict[tuple[str, str], dict[str, Any]] = {}
        self.active: dict[str, dict[str, Any]] = {}

    def preview(
        self,
        store_id: str,
        content: bytes,
        filename: str,
        *,
        mapping: dict[str, str] | None = None,
        source: str = "import",
        as_of: str = "2026-12-25",
    ) -> dict[str, Any]:
        mapping = mapping or {}
        records = matrix(content, filename)
        try:
            headers = [h.strip() for h in next(records)]
        except StopIteration as exc:
            raise ValueError("空导入文件") from exc
        non_empty = [h for h in headers if h]
        if len(non_empty) != len(set(non_empty)):
            raise ValueError("表头存在重复列")
        resolved = [mapping.get(col, col) for col in REQUIRED_COLUMNS]
        missing = [name for name in resolved if name not in headers]
        if missing:
            raise ValueError("缺少必需列：" + ", ".join(missing))
        indexes = [headers.index(name) for name in resolved]

        rows: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for row_num, raw in enumerate(records, 2):
            if not any(raw):
                continue
            try:
                if len(raw) <= max(indexes):
                    raise ValueError("列数不足")
                rec = dict(zip(REQUIRED_COLUMNS, [str(raw[i]).strip() for i in indexes]))
                if rec["store"] != store_id:
                    raise ValueError(f"错店记录：{rec['store']} != {store_id}")
                if not rec["channel"] or not rec["external_id"]:
                    raise ValueError("缺少渠道或外部客户 ID")
                key = (rec["channel"], rec["external_id"])
                if key in seen:
                    raise ValueError(f"批次内重复客户键：{rec['channel']}/{rec['external_id']}")
                seen.add(key)
                if rec["opt_in"] not in ("0", "1", "true", "false"):
                    raise ValueError("opt_in 须为 0/1 或 true/false")
                rows.append({
                    "channel": rec["channel"],
                    "external_id": rec["external_id"],
                    "name": rec["name"] or f"客户-{rec['external_id']}",
                    "marketing_opt_in": rec["opt_in"] in ("1", "true"),
                    "source": source,
                    "as_of": as_of,
                })
            except ValueError as exc:
                errors.append({"row": row_num, "error": str(exc)})

        digest = hashlib.sha256(
            json.dumps({"store": store_id, "source": source, "as_of": as_of, "rows": rows}, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        batch = {
            "version": digest,
            "store_id": store_id,
            "source": source,
            "as_of": as_of,
            "row_count": len(rows),
            "rows": rows,
            "errors": errors,
            "valid": len(errors) == 0 and len(rows) > 0,
        }
        self.staged[(store_id, digest)] = batch
        return {k: v for k, v in batch.items() if k != "rows"}

    def activate(self, store_id: str, version: str, *, previous: str = "") -> dict[str, Any]:
        batch = self.staged.get((store_id, version))
        if not batch:
            raise KeyError("批次不存在或不属于当前店铺")
        if not batch["valid"]:
            raise ValueError("失败批次禁止启用，原活动批次保持不变")
        cur = self.active.get(store_id)
        if cur and cur["version"] == version:
            return {"version": version, "activated": False, "duplicate": True, "imported": 0}
        if (cur["version"] if cur else "") != previous:
            raise RuntimeError("活动批次已变更，请刷新后重试")
        for row in batch["rows"]:
            self.ledger.ensure_customer(
                store_id, row["channel"], row["external_id"],
                name=row["name"], marketing_opt_in=row["marketing_opt_in"],
            )
        self.active[store_id] = batch
        return {"version": version, "activated": True, "duplicate": False, "imported": len(batch["rows"])}

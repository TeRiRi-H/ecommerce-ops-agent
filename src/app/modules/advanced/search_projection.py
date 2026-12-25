"""Rebuildable business search projection with version watermarks, shadow alias swap, and fallback."""
from __future__ import annotations

from typing import Any


def _bigrams(text: str) -> set[str]:
    clean = "".join(ch.lower() for ch in text if ch.strip())
    if len(clean) < 2:
        return {clean} if clean else set()
    return {clean[i : i + 2] for i in range(len(clean) - 1)}


class BusinessSearchProjection:
    """In-memory / ES-compatible projection keeping authoritative authorization re-check on read."""

    def __init__(self, *, connected: bool = True) -> None:
        self.connected = connected
        self.active_alias = "biz_v1"
        self.indices: dict[str, dict[tuple[str, str], dict[str, Any]]] = {"biz_v1": {}}

    def index_event(
        self,
        *,
        store_id: str,
        doc_id: str,
        entity: str,
        version: int,
        text: str,
        index_name: str | None = None,
    ) -> dict[str, Any]:
        target = index_name or self.active_alias
        bucket = self.indices.setdefault(target, {})
        key = (store_id, doc_id)
        existing = bucket.get(key)
        # Reject stale out-of-order events whose version is older than the stored watermark.
        if existing and existing["version"] >= version:
            return {"accepted": False, "reason": "stale_version", "watermark": existing["version"]}
        bucket[key] = {
            "store_id": store_id,
            "doc_id": doc_id,
            "entity": entity,
            "version": version,
            "text": text,
            "tokens": _bigrams(text),
        }
        return {"accepted": True, "watermark": version, "index": target}

    def rebuild_shadow_and_swap(
        self, shadow_name: str, authoritative_docs: list[dict[str, Any]]
    ) -> dict[str, Any]:
        self.indices[shadow_name] = {}
        for doc in authoritative_docs:
            self.index_event(
                store_id=doc["store_id"],
                doc_id=doc["doc_id"],
                entity=doc["entity"],
                version=doc["version"],
                text=doc["text"],
                index_name=shadow_name,
            )
        old_alias = self.active_alias
        self.active_alias = shadow_name
        return {"previous": old_alias, "active": shadow_name, "count": len(self.indices[shadow_name])}

    def search(
        self,
        store_id: str,
        query: str,
        *,
        authorized_doc_ids: set[str],
        authoritative_fallback: list[dict[str, Any]],
        entity: str | None = None,
    ) -> dict[str, Any]:
        q_tokens = _bigrams(query)
        # If ES is disconnected, fall back seamlessly to authoritative storage.
        if not self.connected:
            hits = [
                d for d in authoritative_fallback
                if d["store_id"] == store_id
                and d["doc_id"] in authorized_doc_ids
                and (not entity or d["entity"] == entity)
                and (not query or query.lower() in d["text"].lower())
            ]
            return {"source": "authoritative_fallback", "hits": hits}

        bucket = self.indices.get(self.active_alias, {})
        hits = []
        for (sid, did), doc in bucket.items():
            # Always re-verify store scope and live authorization (revocation takes effect immediately).
            if sid != store_id or did not in authorized_doc_ids:
                continue
            if entity and doc["entity"] != entity:
                continue
            if not query or query.lower() in doc["text"].lower() or (q_tokens and (q_tokens & doc["tokens"])):
                hits.append({k: v for k, v in doc.items() if k != "tokens"})
        return {"source": f"projection:{self.active_alias}", "hits": hits}

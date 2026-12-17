"""Store-scoped hybrid retrieval. The vectorizer is a local lexical fixture."""

import hashlib
import json
import re

import psycopg
from fastapi import HTTPException

from app.config import get_settings
from app.services import full, task_store
from app.infrastructure import telemetry, events
from app.services.knowledge import documents, maintenance

SYNONYMS = {
    "装箱数量": "箱规",
    "每箱": "箱规",
    "包装规格": "箱规",
    "起订量": "起订",
    "最低订货": "起订",
    "运输中": "在途",
}


def terms(text: str) -> list[str]:
    words = []
    for token in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", text.lower()):
        if token.isascii() or len(token) < 2:
            words.append(token)
        else:
            words.extend(token[i : i + 2] for i in range(len(token) - 1))
    return words


def vector(text: str) -> str:
    for alias, target in SYNONYMS.items():
        text = text.replace(alias, target)
    counts = [0] * 384
    for word in terms(text):
        index = int.from_bytes(hashlib.blake2s(word.encode(), digest_size=4).digest(), "big")
        counts[index % 384] += 1 if (index // 384) % 2 == 0 else -1
    return json.dumps(counts)


def vector_ready(db) -> bool:
    return db.execute("""SELECT EXISTS (SELECT FROM pg_attribute
        WHERE attrelid='knowledge_parts'::regclass AND attname='embedding' AND NOT attisdropped) ok""").fetchone()[
        "ok"
    ]


def handle(db, event: dict) -> None:
    key = event["space"], event["store_id"], event["ref"]
    if event["consumer"] == "notice":
        db.execute(
            "INSERT INTO knowledge_notices(space,store_id,version) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            key,
        )
        return
    row = db.execute(
        """SELECT * FROM knowledge_documents WHERE space=%s AND store_id=%s
        AND version=%s AND state='indexing' AND expires>now() FOR UPDATE""",
        key,
    ).fetchone()
    if not row:
        return
    use_vector = vector_ready(db)
    with telemetry.span("knowledge.index"):
        for page, part, text in documents.paragraphs(documents.download(row)):
            db.execute(
                """INSERT INTO knowledge_parts(space,store_id,version,part,page,content,terms)
                VALUES (%s,%s,%s,%s,%s,%s,to_tsvector('simple',%s))""",
                (*key, part, page, text, " ".join(terms(text))),
            )
            if use_vector:
                db.execute(
                    """UPDATE knowledge_parts SET embedding=%s::public.vector WHERE space=%s
                    AND store_id=%s AND version=%s AND part=%s""",
                    (vector(text), *key, part),
                )
    db.execute(
        "UPDATE knowledge_documents SET state='ready' WHERE space=%s AND store_id=%s AND version=%s", key
    )


def run_broker() -> None:
    full.migrate()
    store = documents.client()
    if not store.bucket_exists(documents.BUCKET):
        store.make_bucket(documents.BUCKET)
    events.serve(handle)


def ranking(db, scope, versions, query, use_vector):
    import logging

    eligible = """WITH eligible AS MATERIALIZED (SELECT * FROM knowledge_parts
        WHERE space=%s AND store_id=%s AND version=ANY(%s)) """
    hits = db.execute(
        eligible
        + """SELECT version,part FROM eligible,
        to_tsquery('simple',%s) q WHERE terms @@ q ORDER BY ts_rank(terms,q) DESC, version,part LIMIT 30""",
        (*scope, versions, " | ".join(terms(query))),
    ).fetchall()
    lists = [hits]
    if use_vector:
        try:
            with db.transaction():
                lists.append(
                    db.execute(
                        eligible
                        + """SELECT version,part FROM eligible
                    WHERE (embedding OPERATOR(public.<=>) %s::public.vector)<0.72
                    ORDER BY embedding OPERATOR(public.<=>) %s::public.vector,version,part LIMIT 30""",
                        (*scope, versions, vector(query), vector(query)),
                    ).fetchall()
                )
        except psycopg.Error:
            logging.getLogger(__name__).warning("vector unavailable, using text")
    scores = {}
    for rows in lists:
        for rank, row in enumerate(rows, 1):
            key = row["version"], row["part"]
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
    return sorted(scores, key=scores.get, reverse=True)[:6], len(lists) == 2


@telemetry.span("knowledge.search")
def search(db, user, store: str, query: str, task_id: str = "") -> dict:
    full.authorize(user, store)
    if not get_settings().knowledge_enabled:
        raise HTTPException(503, "检索已关闭，仍可使用经营调查")
    if not terms(query):
        raise HTTPException(422, "请输入商品编号或制度关键词")
    maintenance.throttle(store, user.name)
    scope = full.space(), store
    versions = [
        r["version"]
        for r in db.execute(
            """SELECT version FROM knowledge_documents
        WHERE space=%s AND store_id=%s AND state='active' AND expires>now() ORDER BY version""",
            scope,
        )
    ]
    hybrid = vector_ready(db)
    key = maintenance.cache_key(store, "hash-v1", user.name, user.role, versions, query, hybrid)
    cached = maintenance.cache(lambda r: r.get(key))
    if cached:
        picks = json.loads(cached)
    else:
        picks, mode = ranking(db, scope, versions, query, hybrid)
        if mode == hybrid:
            maintenance.cache(lambda r: r.setex(key, 90, json.dumps(picks)))
        hybrid = mode
    citations = []
    for version, part in picks:
        item = db.execute(
            """SELECT d.version,d.filename,d.expires,p.page,p.part,p.content
            FROM knowledge_documents d JOIN knowledge_parts p USING(space,store_id,version)
            WHERE d.space=%s AND d.store_id=%s AND d.version=%s AND p.part=%s
            AND d.state='active' AND d.expires>clock_timestamp()""",
            (*scope, version, part),
        ).fetchone()
        if item:
            citations.append(item)
    return {
        "mode": "全文 + 本地特征向量" if hybrid else "仅全文",
        "citations": citations,
        **task_store.task_memory(db, store, task_id),
    }


if __name__ == "__main__":
    run_broker()

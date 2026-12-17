import hashlib
import io
import re
from uuid import uuid4

import urllib3
from fastapi import HTTPException
from minio import Minio
from minio.error import MinioException

from app.config import get_settings
from app.services import full
from app.infrastructure import events

BUCKET = "xingfan-knowledge"
MAX_SIZE = 256_000


def client() -> Minio:
    cfg = get_settings()
    if not all((cfg.knowledge_endpoint, cfg.knowledge_access, cfg.knowledge_secret)):
        raise HTTPException(503, "未配置知识库对象存储")
    return Minio(
        cfg.knowledge_endpoint,
        cfg.knowledge_access,
        cfg.knowledge_secret,
        secure=cfg.knowledge_tls,
        http_client=urllib3.PoolManager(timeout=urllib3.Timeout(connect=2, read=6), retries=False),
    )


def upload(key: str, data: bytes) -> None:
    try:
        client().put_object(BUCKET, key, io.BytesIO(data), len(data), content_type="text/plain")
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise HTTPException(503, "知识文件暂存失败") from exc


def download(row: dict) -> bytes:
    try:
        response = client().get_object(BUCKET, row["object_key"])
        try:
            data = response.read(MAX_SIZE + 1)
        finally:
            response.close()
            response.release_conn()
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise HTTPException(503, "暂时无法读取知识文件") from exc
    if hashlib.sha256(data).hexdigest() != row["sha"]:
        raise HTTPException(409, "文件摘要不匹配")
    return data


def paragraphs(data: bytes) -> list[tuple[int, int, str]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(422, "请使用 UTF-8 文本") from exc
    if len(data) > MAX_SIZE or re.search(r"[\x00-\x08\x0b\x0e-\x1f]", text):
        raise HTTPException(422, "文件过大或包含二进制内容")
    result = []
    for page, body in enumerate(text.split("\f"), 1):
        for part in re.split(r"\n\s*\n", body):
            content = part.strip()
            for offset in range(0, len(content), 500):
                result.append((page, len(result) + 1, content[offset : offset + 500]))
    if not 1 <= len(result) <= 500:
        raise HTTPException(422, "请提供 1 至 500 个有效片段")
    return result


def preview(db, user, store: str, name: str, data: bytes, days: int) -> dict:
    if not re.fullmatch(r"[\w .()（）-]{1,90}\.(txt|md)", name, re.I):
        raise HTTPException(422, "仅接受 TXT 或 Markdown 文件")
    pieces = paragraphs(data)
    version = uuid4().hex
    sha = hashlib.sha256(data).hexdigest()
    cfg = get_settings()
    prefix = hashlib.sha256(f"{cfg.full_schema}:{full.space()}".encode()).hexdigest()
    key = f"{prefix}/{store}/{version}/{sha}"
    upload(key, data)
    row = db.execute(
        """INSERT INTO knowledge_documents
        (space,store_id,version,filename,sha,object_key,author,expires)
        VALUES (%s,%s,%s,%s,%s,%s,%s,now()+%s*interval '1 day') RETURNING *""",
        (full.space(), store, version, name, sha, key, user.name, days),
    ).fetchone()
    download(row)
    eid = events.enqueue(db, store, version)
    return {"version": version, "event_id": eid, "count": len(pieces), "preview": pieces[0][2]}


def activate(db, store: str, version: str, previous: str) -> dict:
    scope = full.space(), store
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (str(scope),))
    row = db.execute(
        """SELECT * FROM knowledge_documents WHERE space=%s AND store_id=%s
        AND version=%s AND state='ready' AND expires>now() FOR UPDATE""",
        (*scope, version),
    ).fetchone()
    if not row:
        raise HTTPException(409, "版本不可用，请等待索引或检查有效期")
    current = db.execute(
        """SELECT version FROM knowledge_documents WHERE space=%s AND store_id=%s
        AND filename=%s AND state='active' FOR UPDATE""",
        (*scope, row["filename"]),
    ).fetchone()
    if previous != (current["version"] if current else ""):
        raise HTTPException(409, "制度版本已变化，请刷新")
    db.execute(
        """UPDATE knowledge_documents SET state='superseded' WHERE space=%s
        AND store_id=%s AND version=%s""",
        (*scope, previous),
    )
    db.execute(
        "UPDATE knowledge_documents SET state='active' WHERE space=%s AND store_id=%s AND version=%s",
        (*scope, version),
    )
    return {"version": version, "state": "active"}


def orphans(db, store: str) -> list[str]:
    cfg = get_settings()
    scope = hashlib.sha256(f"{cfg.full_schema}:{full.space()}".encode()).hexdigest()
    known = {
        r["object_key"]
        for r in db.execute(
            "SELECT object_key FROM knowledge_documents WHERE space=%s AND store_id=%s",
            (full.space(), store),
        )
    }
    return [
        obj.object_name
        for obj in client().list_objects(BUCKET, prefix=f"{scope}/{store}/", recursive=True)
        if obj.object_name not in known
    ]

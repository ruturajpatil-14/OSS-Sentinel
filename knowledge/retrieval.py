import hashlib
import math
import os
import re
from collections import Counter
from functools import lru_cache

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.models import Evidence

TERMS = re.compile(r"[\w-]{2,}", re.UNICODE)
DIMENSIONS = 384


class EmbeddingUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=2)
def sentence_encoder(path: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(path, local_files_only=True, trust_remote_code=False)


def embedding_model() -> str:
    if os.getenv("OLLAMA_EMBED_MODEL"):
        revision = os.environ.get("OLLAMA_EMBED_REVISION", "")
        if not revision:
            raise ValueError("Set OLLAMA_EMBED_REVISION to the model digest")
        return f"ollama:{revision}"
    if os.getenv("SENTENCE_MODEL_PATH"):
        return f"local:{os.environ['SENTENCE_MODEL_REVISION']}"
    return "hash-words-v1"


def embed(content: str) -> list[float]:
    if model := os.getenv("OLLAMA_EMBED_MODEL"):
        base = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        try:
            response = httpx.post(
                f"{base}/api/embed",
                json={"input": content, "model": model},
                timeout=httpx.Timeout(8, connect=2),
                follow_redirects=False,
            )
            response.raise_for_status()
            values = response.json()["embeddings"][0]
            if not isinstance(values, list) or len(values) != DIMENSIONS:
                raise ValueError("Invalid Ollama embedding dimensions")
            if not all(type(value) in {float, int} and math.isfinite(value) for value in values) or not any(
                values
            ):
                raise ValueError("Invalid Ollama embedding values")
            return values
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise EmbeddingUnavailable("Ollama did not return a usable embedding") from exc
    if path := os.getenv("SENTENCE_MODEL_PATH"):
        values = sentence_encoder(path).encode(content, normalize_embeddings=True).tolist()
        if len(values) != DIMENSIONS:
            raise ValueError(f"Expected {DIMENSIONS} embedding dimensions")
        return values
    result = [0.0] * DIMENSIONS
    for token in TERMS.findall(content.casefold()):
        hashed = hashlib.blake2b(token.encode(), digest_size=8).digest()
        result[int.from_bytes(hashed, "big") % DIMENSIONS] += 1 if hashed[0] & 1 else -1
    norm = math.sqrt(sum(value * value for value in result)) or 1
    return [value / norm for value in result]


def chunks(body: str) -> list[str]:
    words = body.split()
    return [" ".join(words[start : start + 120]) for start in range(0, len(words), 100)] if words else []


def index_evidence(db: Session, *, package_id: str | None = None) -> int:
    if db.get_bind().dialect.name != "postgresql":
        return 0
    model = embedding_model()
    query = (
        select(Evidence)
        .where(
            text(
                "NOT EXISTS (SELECT 1 FROM evidence_chunks WHERE evidence_id = evidence.id AND model = :model)"
            )
        )
        .params(model=model)
    )
    if package_id:
        query = query.where(Evidence.package_id == package_id)
    count = 0
    for row in db.scalars(query.execution_options(yield_per=100)):
        for ordinal, chunk in enumerate(chunks(f"{row.title}. {row.body}")):
            db.execute(
                text(
                    "INSERT INTO evidence_chunks (evidence_id, ordinal, body, embedding, model) "
                    "VALUES (:id, :ordinal, :body, CAST(:embedding AS vector), :model) "
                    "ON CONFLICT DO NOTHING"
                ),
                {
                    "id": row.id,
                    "ordinal": ordinal,
                    "body": chunk,
                    "embedding": str(embed(chunk)),
                    "model": model,
                },
            )
            count += 1
    return count


def citation(row: Evidence, content: str | None = None) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "url": row.source_url,
        "excerpt": content or row.body,
        "kind": row.kind,
        "package_id": row.package_id,
        "details": row.details,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "observed_at": row.observed_at.isoformat(),
    }


def search(
    db: Session,
    question: str,
    package_id: str | None = None,
    *,
    ecosystem: str | None = None,
    before=None,
    limit: int = 8,
) -> list[dict]:
    query_terms = Counter(TERMS.findall(question.casefold()))
    if not query_terms:
        return []
    if db.get_bind().dialect.name == "postgresql":
        params = {
            "model": embedding_model(),
            "q": question,
            "limit": limit * 5,
        }
        filters = ["c.model = :model"]
        if package_id:
            params["package"] = package_id
            filters.append("e.package_id = :package")
        if ecosystem:
            params["ecosystem"] = ecosystem
            filters.append("p.ecosystem = :ecosystem")
        if before:
            params["before"] = before
            filters.extend(
                ["e.observed_at <= :before", "(e.published_at IS NULL OR e.published_at <= :before)"]
            )
        clause = " AND ".join(filters)
        base = (
            "SELECT c.evidence_id, c.ordinal, c.body FROM evidence_chunks c "
            "JOIN evidence e ON e.id = c.evidence_id JOIN packages p ON p.id = e.package_id "
            f"WHERE {clause}"
        )
        scores: Counter = Counter()
        contents = {}
        signals = [
            " AND c.document @@ plainto_tsquery('simple', :q) "
            "ORDER BY ts_rank(c.document, plainto_tsquery('simple', :q)) DESC, c.evidence_id, c.ordinal ",
        ]
        try:
            params["vector"] = str(embed(question))
        except EmbeddingUnavailable:
            pass
        else:
            signals.append(
                " AND c.embedding <=> CAST(:vector AS vector) < 0.86 "
                "ORDER BY c.embedding <=> CAST(:vector AS vector), c.evidence_id, c.ordinal "
            )
        for signal in signals:
            records = db.execute(text(base + signal + " LIMIT :limit"), params).all()
            seen = set()
            for rank, result in enumerate(records, 1):
                if result.evidence_id not in seen:
                    scores[result.evidence_id] += 1 / (30 + rank)
                    contents.setdefault(result.evidence_id, result.body)
                    seen.add(result.evidence_id)
        if scores:
            rows = {row.id: row for row in db.scalars(select(Evidence).where(Evidence.id.in_(scores)))}
            return [citation(rows[key], contents[key]) for key, _ in scores.most_common(limit) if key in rows]
    query = select(Evidence)
    if package_id:
        query = query.where(Evidence.package_id == package_id)
    if ecosystem:
        from backend.app.models import Package

        query = query.join(Package, Evidence.package_id == Package.id).where(Package.ecosystem == ecosystem)
    if before:
        from sqlalchemy import or_

        query = query.where(
            Evidence.observed_at <= before,
            or_(Evidence.published_at.is_(None), Evidence.published_at <= before),
        )
    items = []
    for row in db.scalars(query.order_by(Evidence.observed_at.desc()).limit(500)):
        words = Counter(TERMS.findall(f"{row.title} {row.kind} {row.body}".casefold()))
        relevance = sum((words & query_terms).values())
        if relevance:
            items.append((relevance, row))
    return [citation(row) for _, row in sorted(items, key=lambda value: -value[0])[:limit]]

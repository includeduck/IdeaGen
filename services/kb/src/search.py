"""Hybrid retrieval: Postgres full-text + pgvector cosine, fused with reciprocal rank fusion,
then a cross-encoder reranks the fused candidates. Every hit is a chunk with a citation id."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from idea_schemas import EvidenceItem
from idea_schemas.api.internal import SearchFilters, SearchRequest
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from . import ml

CANDIDATES = int(os.environ.get("KB_CANDIDATES", "40"))
"""How many hits each retriever contributes before fusion."""
RERANK_POOL = int(os.environ.get("KB_RERANK_POOL", "30"))
RRF_K = 60
QUOTE_CHARS = 400


@dataclass
class Hit:
    chunk_id: str
    card_id: str
    text: str
    source: str
    url: str
    score: float = 0.0


def _where(f: SearchFilters) -> tuple[str, dict[str, Any]]:
    clauses, params = [], {}
    if f.sources:
        clauses.append("ch.source = ANY(:sources)")
        params["sources"] = [s.value for s in f.sources]
    if f.niches:
        clauses.append("ch.niche_tags && :niches")
        params["niches"] = list(f.niches)
    if f.date_from:
        clauses.append("ch.published_at >= :date_from")
        params["date_from"] = f.date_from
    if f.date_to:
        clauses.append("ch.published_at <= :date_to")
        params["date_to"] = f.date_to
    return (" AND " + " AND ".join(clauses)) if clauses else "", params


_SELECT = (
    "SELECT ch.chunk_id, ch.card_id, ch.text, ch.source, c.url "
    "FROM kb_chunks ch JOIN kb_cards c ON c.id = ch.card_id"
)


def vector_hits(s: Session, query: str, f: SearchFilters, n: int) -> list[Hit]:
    where, params = _where(f)
    sql = text(f"{_SELECT} WHERE true{where} ORDER BY ch.embedding <=> CAST(:q AS vector) LIMIT :n")
    rows = s.execute(sql, {**params, "q": str(ml.embed_query(query)), "n": n})
    return [Hit(*r) for r in rows]


def keyword_hits(s: Session, query: str, f: SearchFilters, n: int) -> list[Hit]:
    where, params = _where(f)
    sql = text(
        f"{_SELECT}, websearch_to_tsquery('english', :q) AS tq WHERE ch.tsv @@ tq{where} "
        "ORDER BY ts_rank_cd(ch.tsv, tq) DESC LIMIT :n"
    )
    rows = s.execute(sql, {**params, "q": any_word(query), "n": n})
    return [Hit(*r) for r in rows]


_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#.-]*")


def any_word(query: str) -> str:
    """websearch_to_tsquery ANDs every word, so a natural-language question matches almost
    nothing. Join the words with "or": a chunk matching any word is a candidate, and
    ts_rank_cd ranks chunks that match more (and rarer) words higher."""
    words = _WORD.findall(query)
    return " or ".join(words) if words else query


def rrf(*ranked: list[Hit], k: int = RRF_K) -> list[Hit]:
    """Reciprocal rank fusion: score = sum 1/(k + rank) over the lists a hit appears in."""
    fused: dict[str, Hit] = {}
    for hits in ranked:
        for rank, h in enumerate(hits, start=1):
            cur = fused.setdefault(h.chunk_id, Hit(h.chunk_id, h.card_id, h.text, h.source, h.url))
            cur.score += 1.0 / (k + rank)
    return sorted(fused.values(), key=lambda h: (-h.score, h.chunk_id))


def search(s: Session, req: SearchRequest, use_rerank: bool = True) -> list[EvidenceItem]:
    fused = rrf(
        vector_hits(s, req.query, req.filters, CANDIDATES),
        keyword_hits(s, req.query, req.filters, CANDIDATES),
    )
    pool = fused[: max(req.top_k, RERANK_POOL)]
    if use_rerank and pool:
        for h, sc in zip(pool, ml.rerank(req.query, [h.text for h in pool]), strict=True):
            h.score = sc
        pool.sort(key=lambda h: (-h.score, h.chunk_id))
    now = datetime.now(UTC)
    return [
        EvidenceItem(
            evidence_id=h.chunk_id,
            card_id=h.card_id,
            quote=h.text[:QUOTE_CHARS],
            source=h.source,  # type: ignore[arg-type]
            url=h.url,  # type: ignore[arg-type]
            retrieved_at=now,
            relevance=round(h.score, 4),
        )
        for h in pool[: req.top_k]
    ]


def evidence_by_ids(s: Session, ids: list[str]) -> list[EvidenceItem]:
    """Resolve citation ids (for the verdict card's evidence links). Unknown ids are skipped."""
    if not ids:
        return []
    sql = text(f"{_SELECT} WHERE ch.chunk_id IN :ids").bindparams(bindparam("ids", expanding=True))
    rows = {r[0]: Hit(*r) for r in s.execute(sql, {"ids": ids})}
    now = datetime.now(UTC)
    return [
        EvidenceItem(
            evidence_id=h.chunk_id,
            card_id=h.card_id,
            quote=h.text[:QUOTE_CHARS],
            source=h.source,  # type: ignore[arg-type]
            url=h.url,  # type: ignore[arg-type]
            retrieved_at=now,
        )
        for i in ids
        if (h := rows.get(i))
    ]

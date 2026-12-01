"""M6 Knowledge Base API: hybrid search with reranking, evidence lookup by citation id,
freshness and coverage stats."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from idea_schemas import EvidenceItem
from idea_schemas.api.internal import Health, Ready, SearchRequest, SearchResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import ml, search
from .db import session_factory

USE_RERANK = os.environ.get("KB_RERANK", "1") == "1"
_state: dict[str, bool] = {"models": False}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Load models at start-up, not on the first request (they are baked into the image).
    ml.embedder()
    if USE_RERANK:
        ml.reranker()
    _state["models"] = True
    yield


app = FastAPI(title="IdeaGen M6 Knowledge Base", version="1.0.0", lifespan=lifespan)


def db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


DB = Annotated[Session, Depends(db)]


@app.get("/health")
def health() -> Health:
    return Health(service="kb", version=app.version)


@app.get("/ready")
def ready(response: Response, s: DB) -> Ready:
    try:
        s.execute(text("SELECT 1 FROM kb_chunks LIMIT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    ok = db_ok and _state["models"]
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks={"postgres": db_ok, "models": _state["models"]})


@app.post("/search")
def post_search(body: SearchRequest, s: DB) -> SearchResponse:
    return SearchResponse(items=search.search(s, body, use_rerank=USE_RERANK))


@app.get("/evidence")
def get_evidence(
    s: DB, ids: Annotated[str, Query(description="Comma-separated citation ids")]
) -> list[EvidenceItem]:
    wanted = [i.strip() for i in ids.split(",") if i.strip()]
    if len(wanted) > 100:
        raise HTTPException(status_code=422, detail="at most 100 ids per request")
    return search.evidence_by_ids(s, wanted)


@app.get("/stats")
def stats(s: DB) -> dict[str, Any]:
    """Freshness and coverage, for the drift report and the report's KB section."""
    per_source = [
        dict(r._mapping)
        for r in s.execute(
            text(
                "SELECT source, count(*) AS cards, max(fetched_at) AS newest_fetch, "
                "min(fetched_at) AS oldest_fetch, "
                "round(100.0 * avg((fetched_at > now() - interval '30 days')::int), 1) "
                "AS pct_fetched_last_30d, count(published_at) AS with_publish_date "
                "FROM kb_cards GROUP BY source ORDER BY source"
            )
        )
    ]
    top_tags = [
        dict(r._mapping)
        for r in s.execute(
            text(
                "SELECT tag, count(*) AS cards FROM kb_cards, unnest(niche_tags) AS tag "
                "GROUP BY tag ORDER BY cards DESC, tag LIMIT 25"
            )
        )
    ]
    totals = dict(
        s.execute(
            text(
                "SELECT (SELECT count(*) FROM kb_cards) AS cards, "
                "(SELECT count(*) FROM kb_chunks) AS chunks, "
                "(SELECT count(DISTINCT source) FROM kb_cards) AS sources"
            )
        )
        .one()
        ._mapping
    )
    runs = [
        dict(r._mapping)
        for r in s.execute(
            text(
                "SELECT run_id, source, finished_at, read, added, updated, unchanged, dropped, "
                "drop_reasons FROM kb_ingestion_runs ORDER BY started_at DESC LIMIT 5"
            )
        )
    ]
    return {"totals": totals, "per_source": per_source, "top_tags": top_tags, "last_runs": runs}

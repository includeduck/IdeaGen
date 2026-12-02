"""M7 Niche and Trend Analyst API. Reads cards and first-chunk embeddings from the KB tables
(read-only), builds niches in memory at start-up and on POST /rebuild (e.g. after the nightly
ingestion), and serves niches, monthly series, trends and gaps.

    GET  /niches                 named niches with size, trend and slope
    GET  /niches/{id}            one niche: monthly series and example card ids
    GET  /gaps                   pain-without-products niches with complaint evidence ids
    GET  /niche-of?card_ids=...  which niche a set of cards falls into (majority), with trend
    POST /rebuild                recompute from the current KB
"""

from __future__ import annotations

import os
import threading
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Any

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Response
from idea_schemas.api.internal import Health, Ready
from sqlalchemy import create_engine, text

from . import niches as nm

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/ideagen"
)
_state: dict[str, Any] = {"niches": [], "by_card": {}, "built_at": None, "error": None}
_lock = threading.Lock()


def load_cards() -> list[nm.Card]:
    eng = create_engine(DATABASE_URL, pool_pre_ping=True)
    try:
        with eng.connect() as c:
            rows = c.execute(
                text(
                    "SELECT c.id, c.source, c.name, c.summary, c.niche_tags, c.published_at, "
                    "ch.embedding::text, ch.text FROM kb_cards c "
                    "JOIN kb_chunks ch ON ch.card_id = c.id AND ch.idx = 0"
                )
            ).all()
    finally:
        eng.dispose()
    return [
        nm.Card(
            id=r[0],
            source=r[1],
            name=r[2],
            summary=r[3],
            tags=list(r[4] or []),
            published=r[5],
            vec=np.array(r[6].strip("[]").split(","), dtype=float),
            first_chunk=r[7],
        )
        for r in rows
    ]


def rebuild() -> dict[str, Any]:
    cards = load_cards()
    built = nm.build(cards, datetime.now(UTC).date())
    with _lock:
        _state["niches"] = built
        _state["by_card"] = {cid: n.id for n in built for cid in n.card_ids}
        _state["built_at"] = datetime.now(UTC).isoformat()
        _state["error"] = None
    return {"cards": len(cards), "niches": len(built), "built_at": _state["built_at"]}


RETRY_FIRST_S = float(os.environ.get("ANALYST_RETRY_FIRST_S", "5"))
RETRY_MAX_S = float(os.environ.get("ANALYST_RETRY_MAX_S", "60"))


def build_until_ready(stop: threading.Event) -> None:
    """Keep trying to build the niches until it works, so a cold start never leaves M7 stuck
    unready. After a Docker or cluster restart Postgres may come up after this pod, and the KB
    may still be empty until ingestion runs. Waits 5 s, 10 s, 20 s ... up to 60 s between tries."""
    wait = RETRY_FIRST_S
    while not stop.is_set():
        try:
            result = rebuild()
            if result["niches"]:
                return
            _state["error"] = "knowledge base has no cards yet"
        except Exception as exc:  # Postgres not up, KB not migrated yet, ...
            _state["error"] = f"{type(exc).__name__}: {exc}"[:300]
        stop.wait(wait)
        wait = min(wait * 2, RETRY_MAX_S)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    threading.Thread(target=build_until_ready, args=(stop,), daemon=True, name="niches").start()
    yield
    stop.set()


app = FastAPI(title="IdeaGen M7 Niche and Trend Analyst", version="0.4.0", lifespan=lifespan)


def _summary(n: nm.Niche) -> dict[str, Any]:
    return {k: v for k, v in asdict(n).items() if k not in ("card_ids", "series")}


@app.get("/health")
def health() -> Health:
    return Health(service="analyst", version=app.version)


@app.get("/ready")
def ready(response: Response) -> Ready:
    ok = bool(_state["niches"])  # false while build_until_ready is still trying (see "error")
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks={"niches_built": ok})


@app.post("/rebuild")
def post_rebuild() -> dict[str, Any]:
    return rebuild()


@app.get("/niches")
def get_niches() -> dict[str, Any]:
    return {
        "built_at": _state["built_at"],
        "error": _state["error"],  # why the last build attempt failed, while still retrying
        "niches": [_summary(n) for n in _state["niches"]],
    }


@app.get("/niches/{niche_id}")
def get_niche(niche_id: int) -> dict[str, Any]:
    n = next((x for x in _state["niches"] if x.id == niche_id), None)
    if n is None:
        raise HTTPException(status_code=404, detail="no such niche")
    return {**_summary(n), "series": n.series, "example_card_ids": n.card_ids[:10]}


@app.get("/gaps")
def get_gaps(top: Annotated[int, Query(ge=1, le=50)] = 10) -> list[dict[str, Any]]:
    return [_summary(n) for n in nm.gaps(_state["niches"], top)]


@app.get("/niche-of")
def niche_of(card_ids: Annotated[str, Query(max_length=4000)]) -> dict[str, Any]:
    """Majority niche of the given cards (e.g. an idea's retrieved evidence) with its trend."""
    ids = [i.split("#")[0] for i in card_ids.split(",") if i.strip()]
    votes = Counter(_state["by_card"][i] for i in ids if i in _state["by_card"])
    if not votes:
        raise HTTPException(status_code=404, detail="none of these cards are in a niche")
    nid = votes.most_common(1)[0][0]
    n = next(x for x in _state["niches"] if x.id == nid)
    return {**_summary(n), "votes": votes[nid], "of": len(ids)}

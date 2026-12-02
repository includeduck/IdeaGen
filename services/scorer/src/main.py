"""M10 Scoring Model service: ``POST /score`` (ScoreRequest -> DimensionScore)."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI, Response
from idea_schemas import Dimension, DimensionScore, TraceKind, TraceRecord
from idea_schemas.api.internal import Health, Ready, ScoreRequest

from . import scoring

AGENTOPS_URL = os.environ.get("AGENTOPS_URL", "http://agentops:8000").rstrip("/")
app = FastAPI(title="IdeaGen M10 Scoring Model", version="0.4.0")


@app.get("/health")
def health() -> Health:
    return Health(service="scorer", version=app.version)


@app.get("/ready")
def ready(response: Response) -> Ready:
    try:
        rubrics_ok = all(scoring.rubric(d) for d in Dimension)
    except Exception:
        rubrics_ok = False
    if not rubrics_ok:
        response.status_code = 503
    return Ready(ready=rubrics_ok, checks={"rubrics": rubrics_ok})


USAGE_HEADERS = ("X-LLM-Calls", "X-LLM-Tokens", "X-LLM-Cost-USD")
"""Model usage of this scoring, for the caller's run budget. Sent as headers because the body is
the frozen DimensionScore contract."""


@app.post("/score")
def post_score(body: ScoreRequest, response: Response) -> DimensionScore:
    t0 = time.monotonic()
    out = scoring.score(body, local=scoring.provider(), other=scoring.hosted_other)
    _trace(body, out, int((time.monotonic() - t0) * 1000))
    calls, tokens, cost = usage(out)
    response.headers[USAGE_HEADERS[0]] = str(calls)
    response.headers[USAGE_HEADERS[1]] = str(tokens)
    response.headers[USAGE_HEADERS[2]] = f"{cost:.6f}"
    return out.score


def usage(out: scoring.Outcome) -> tuple[int, int, float]:
    return (
        len(out.calls),
        sum(c.tokens_in + c.tokens_out for c in out.calls),
        sum(c.cost_usd for c in out.calls),
    )


def _trace(req: ScoreRequest, out: scoring.Outcome, latency_ms: int) -> None:
    """One llm_call record per scoring (tokens summed over the retry), best effort."""
    if not req.run_id:
        return
    rec = TraceRecord(
        run_id=req.run_id,
        step_id=int(time.time_ns() % 1_000_000_000),
        agent=f"{req.dimension.value}_scorer",
        kind=TraceKind.LLM_CALL,
        tool="score",
        input=f"{req.dimension.value} with {len(req.evidence)} evidence items",
        output=(
            f"abstained: {out.score.abstain_reason}"
            if out.score.abstained
            else f"score {out.score.score} conf {out.score.confidence}"
        ),
        tokens_in=sum(c.tokens_in for c in out.calls),
        tokens_out=sum(c.tokens_out for c in out.calls),
        cost_usd=sum(c.cost_usd for c in out.calls),
        latency_ms=latency_ms,
        retries=max(0, len(out.calls) - 1),
        model=out.score.model,
        fallback=out.fallback,
        error=None if not out.score.abstained else out.score.abstain_reason,
        ts=datetime.now(UTC),
    )
    try:
        httpx.post(f"{AGENTOPS_URL}/trace", json=rec.model_dump(mode="json"), timeout=2.0)
    except httpx.HTTPError:
        pass

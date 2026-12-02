"""M8 Idea Generator agents service (internal, called by M3 during Discover and Challenge)."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import FastAPI
from idea_schemas import Contract, EvidenceItem, StudentProfile, TraceKind, TraceRecord
from idea_schemas.api.internal import Health, LLMResponse, Ready
from pydantic import Field

from . import agents

AGENTOPS_URL = os.environ.get("AGENTOPS_URL", "http://agentops:8000").rstrip("/")
app = FastAPI(title="IdeaGen M8 Idea Generator agents", version="0.5.0")


class IdeateRequest(Contract):
    run_id: str
    profile: StudentProfile
    niche: str | None = None
    count: Annotated[int, Field(ge=1, le=8)] = 4
    gaps: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[EvidenceItem]


class GapRequest(Contract):
    run_id: str
    idea: dict[str, Any]
    evidence: list[EvidenceItem]


class SkepticRequest(Contract):
    run_id: str
    idea_text: str
    evidence: list[EvidenceItem]


class AgentResult(Contract):
    result: Any
    llm_calls: int
    tokens: int
    cost_usd: float = 0.0


@app.get("/health")
def health() -> Health:
    return Health(service="ideation", version=app.version)


@app.get("/ready")
def ready() -> Ready:
    return Ready(ready=True, checks={})


def _done(
    run_id: str, agent: str, inp: str, out: str, calls: list[LLMResponse], t0: float, result: Any
) -> AgentResult:
    rec = TraceRecord(
        run_id=run_id,
        step_id=int(time.time_ns() % 1_000_000_000),
        agent=agent,
        kind=TraceKind.LLM_CALL,
        tool="llm_chat",
        input=inp[:300],
        output=out[:300],
        tokens_in=sum(c.tokens_in for c in calls),
        tokens_out=sum(c.tokens_out for c in calls),
        cost_usd=sum(c.cost_usd for c in calls),
        latency_ms=int((time.monotonic() - t0) * 1000),
        model=next((c.model for c in calls if c.model), None),
        fallback=any(len(c.attempts) > 1 for c in calls),
        error=None if all(c.ok for c in calls) else "model unavailable",
        ts=datetime.now(UTC),
    )
    try:
        httpx.post(f"{AGENTOPS_URL}/trace", json=rec.model_dump(mode="json"), timeout=2.0)
    except httpx.HTTPError:
        pass
    return AgentResult(
        result=result,
        llm_calls=len(calls),
        tokens=sum(c.tokens_in + c.tokens_out for c in calls),
        cost_usd=round(sum(c.cost_usd for c in calls), 6),
    )


@app.post("/ideate")
def ideate(body: IdeateRequest) -> AgentResult:
    t0 = time.monotonic()
    ideas, calls = agents.ideate(
        body.profile, body.gaps, body.evidence, body.count, body.niche, run_id=body.run_id
    )
    return _done(
        body.run_id,
        "ideator",
        f"{body.count} ideas, niche {body.niche}",
        f"{len(ideas)} ideas: " + "; ".join(i.title for i in ideas),
        calls,
        t0,
        [i.model_dump() for i in ideas],
    )


@app.post("/gaps")
def gaps(body: GapRequest) -> AgentResult:
    t0 = time.monotonic()
    idea, calls = agents.analyse_gaps(
        agents.Idea.model_validate(body.idea), body.evidence, run_id=body.run_id
    )
    return _done(
        body.run_id,
        "gap_analyst",
        idea.title,
        idea.details or "no gaps added",
        calls,
        t0,
        idea.model_dump(),
    )


@app.post("/skeptic")
def skeptic(body: SkepticRequest) -> AgentResult:
    t0 = time.monotonic()
    objs, calls = agents.object_to(body.idea_text, body.evidence, run_id=body.run_id)
    return _done(
        body.run_id,
        "skeptic",
        body.idea_text[:120],
        f"{len(objs)} objections ({sum(o.fatal for o in objs)} fatal)",
        calls,
        t0,
        [o.model_dump(mode="json") for o in objs],
    )

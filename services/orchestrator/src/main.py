"""M3 Orchestrator, Day 2 thin slice.

Validate runs end to end through the real M11 Verdict Engine, but the four scorers are
placeholders (model ``stub@v0``, one placeholder evidence id) until M6/M9/M10 exist (Day 4).
The state machine, budgets, retries, clarifying questions and Discover arrive on Days 4-5.
"""

from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any

import httpx
from fastapi import FastAPI, Response
from idea_schemas import (
    Dimension,
    DimensionScore,
    GateInputs,
    StudentProfile,
    Verdict,
    VerdictRequest,
)
from idea_schemas.api.internal import Health, Ready
from pydantic import BaseModel, Field

log = logging.getLogger("orchestrator")
PROFILE_URL = os.environ.get("PROFILE_URL", "http://profile:8000").rstrip("/")
VERDICT_URL = os.environ.get("VERDICT_URL", "http://verdict:8000").rstrip("/")
TIMEOUT = httpx.Timeout(15.0, connect=3.0)

app = FastAPI(title="IdeaGen M3 Orchestrator", version="0.2.0")
_pool = ThreadPoolExecutor(max_workers=int(os.environ.get("RUN_WORKERS", "4")))


class StartRun(BaseModel):
    """Body of ``POST /runs/{id}/start`` (gateway -> orchestrator, internal)."""

    run_id: str
    kind: str
    idea_id: str
    version: int
    title: str
    text: str
    profile: StudentProfile
    budget_usd: Annotated[float, Field(ge=0)]
    rubrics_version: str


@app.get("/health")
def health() -> Health:
    return Health(service="orchestrator", version=app.version)


def _up(url: str) -> bool:
    try:
        return httpx.get(f"{url}/ready", timeout=2.0).status_code == 200
    except httpx.HTTPError:
        return False


@app.get("/ready")
def ready(response: Response) -> Ready:
    """Ready when M2 is reachable (runs cannot even be recorded without it). M11 is reported
    but not required: if it is down, runs end as ``failed`` with the reason, visibly."""
    checks = {"profile": _up(PROFILE_URL), "verdict": _up(VERDICT_URL)}
    ok = checks["profile"]
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks=checks)


@app.post("/runs/{run_id}/start", status_code=202)
def start(run_id: str, body: StartRun) -> dict[str, str]:
    _pool.submit(_run_validate, body)
    return {"run_id": run_id, "status": "queued"}


# ---------------------------------------------------------------- the Day 2 Validate path


def stub_scores(profile: StudentProfile, rubrics_version: str) -> list[DimensionScore]:
    """Placeholder scorers: fixed mid-range scores, clearly labelled, never presented as real."""
    base = {
        Dimension.DEMAND_PAIN: 3.0,
        Dimension.COMPETITION: 2.5,
        Dimension.DIFFERENTIATION: 3.0,
        Dimension.FEASIBILITY: 3.5,
        Dimension.RISK: 4.0,
        Dimension.LEARNING: 4.0,
    }
    return [
        DimensionScore(
            dimension=d,
            score=s,
            confidence=0.6,
            evidence_ids=["card_stub#c0"],
            features={},
            reason="Placeholder score from the Day 2 stub scorer; real scorers arrive with M9.",
            rubric_version=f"{d.value}@v1",
            model="stub@v0",
        )
        for d, s in base.items()
    ]


def build_request(body: StartRun) -> VerdictRequest:
    return VerdictRequest(
        idea_id=body.idea_id,
        version=body.version,
        run_id=body.run_id,
        profile=body.profile,
        scores=stub_scores(body.profile, body.rubrics_version),
        gate_inputs=GateInputs(
            n_sources=3,
            n_platforms=2,
            estimated_build_hours=round(body.profile.available_hours * 0.5, 1),
        ),
        rubrics_version=body.rubrics_version,
    )


def _patch(client: httpx.Client, run_id: str, data: dict[str, Any]) -> None:
    r = client.patch(f"{PROFILE_URL}/runs/{run_id}", json=data)
    r.raise_for_status()


def _run_validate(body: StartRun) -> None:
    with httpx.Client(timeout=TIMEOUT) as c:
        try:
            _patch(c, body.run_id, {"status": "running"})
            req = build_request(body)
            r = c.post(f"{VERDICT_URL}/verdict", json=req.model_dump(mode="json"))
            r.raise_for_status()
            verdict = Verdict.model_validate(r.json())
            _patch(c, body.run_id, {"status": "done", "verdict": verdict.model_dump(mode="json")})
        except Exception as exc:  # any failure ends the run visibly, never silently
            log.exception("run %s failed", body.run_id)
            try:
                _patch(
                    c, body.run_id, {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
                )
            except httpx.HTTPError:
                log.exception("could not mark run %s failed", body.run_id)

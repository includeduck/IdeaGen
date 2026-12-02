"""M3 Orchestrator: runs the Validate workflow as an explicit state machine (brief 3.2).

    intake -> assess (M9: 4 scorers in parallel, evidence from M6, scores via M10)
           -> budget check -> verdict (M11, deterministic) -> card (stored in M2)

Every transition is a trace record in M13; the verdict decision is recorded with its full
input so ``python -m src.replay <run_id>`` (M13) can reproduce it without any model call.
Budgets (model calls, tokens, dollars) are enforced here: going over stops the run visibly.
Challenge (M8 Skeptic + M12 critic) and clarifying questions plug in at the marked steps.
"""

from __future__ import annotations

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any

import httpx
from fastapi import FastAPI, Response
from idea_schemas import (
    DimensionScore,
    GateInputs,
    StudentProfile,
    TraceKind,
    TraceRecord,
    Verdict,
    VerdictRequest,
)
from idea_schemas.api.internal import Health, Ready
from pydantic import BaseModel, Field

log = logging.getLogger("orchestrator")
PROFILE_URL = os.environ.get("PROFILE_URL", "http://profile:8000").rstrip("/")
VERDICT_URL = os.environ.get("VERDICT_URL", "http://verdict:8000").rstrip("/")
VALIDATORS_URL = os.environ.get("VALIDATORS_URL", "http://validators:8000").rstrip("/")
AGENTOPS_URL = os.environ.get("AGENTOPS_URL", "http://agentops:8000").rstrip("/")
MAX_LLM_CALLS = int(os.environ.get("RUN_MAX_LLM_CALLS", "40"))
MAX_TOKENS = int(os.environ.get("RUN_MAX_TOKENS", "120000"))
ASSESS_TIMEOUT = httpx.Timeout(float(os.environ.get("ASSESS_TIMEOUT_S", "600")), connect=3.0)
TIMEOUT = httpx.Timeout(30.0, connect=3.0)

app = FastAPI(title="IdeaGen M3 Orchestrator", version="0.4.0")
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


class State(StrEnum):
    INTAKE = "intake"
    ASSESS = "assess"
    BUDGET = "budget_check"
    VERDICT = "verdict"
    CARD = "card"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped_budget"


@dataclass
class Run:
    body: StartRun
    http: Any
    step: int = 0
    spent_usd: float = 0.0
    llm_calls: int = 0
    tokens: int = 0

    def trace(
        self, agent: str, kind: TraceKind, tool: str, inp: str, out: str, t0: float, **kw: Any
    ) -> None:
        self.step += 1
        rec = TraceRecord(
            run_id=self.body.run_id,
            step_id=self.step,
            agent=agent,
            kind=kind,
            tool=tool,
            input=inp,
            output=out,
            latency_ms=int((time.monotonic() - t0) * 1000),
            ts=datetime.now(UTC),
            **kw,
        )
        try:
            self.http.post(f"{AGENTOPS_URL}/trace", json=rec.model_dump(mode="json"), timeout=2.0)
        except Exception:  # tracing must never break a run
            log.warning("trace write failed for %s", self.body.run_id)

    def transition(self, state: State, why: str = "") -> None:
        self.trace(
            "orchestrator",
            TraceKind.DECISION,
            "state",
            "",
            f"{state.value} {why}".strip(),
            time.monotonic(),
        )

    def patch(self, data: dict[str, Any]) -> None:
        r = self.http.patch(f"{PROFILE_URL}/runs/{self.body.run_id}", json=data, timeout=TIMEOUT)
        r.raise_for_status()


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
    """Ready when M2 is reachable (runs cannot even be recorded without it). The other
    services are reported but not required: if one is down, runs end visibly as failed."""
    checks = {
        "profile": _up(PROFILE_URL),
        "verdict": _up(VERDICT_URL),
        "validators": _up(VALIDATORS_URL),
        "agentops": _up(AGENTOPS_URL),
    }
    ok = checks["profile"]
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks=checks)


@app.post("/runs/{run_id}/start", status_code=202)
def start(run_id: str, body: StartRun) -> dict[str, str]:
    _pool.submit(run_validate, body)
    return {"run_id": run_id, "status": "queued"}


def over_budget(run: Run) -> str | None:
    if run.llm_calls > MAX_LLM_CALLS:
        return f"{run.llm_calls} model calls > limit {MAX_LLM_CALLS}"
    if run.tokens > MAX_TOKENS:
        return f"{run.tokens} tokens > limit {MAX_TOKENS}"
    if run.spent_usd > run.body.budget_usd:
        return f"${run.spent_usd:.4f} > budget ${run.body.budget_usd:.2f}"
    return None


def run_validate(body: StartRun, http: Any = None) -> State:
    with httpx.Client(timeout=TIMEOUT) as default_http:
        run = Run(body, http or default_http)
        try:
            return _validate(run)
        except Exception as exc:  # any failure ends the run visibly, never silently
            log.exception("run %s failed", body.run_id)
            run.transition(State.FAILED, f"{type(exc).__name__}: {exc}"[:300])
            try:
                run.patch({"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:500]})
            except Exception:
                log.exception("could not mark run %s failed", body.run_id)
            return State.FAILED


def _validate(run: Run) -> State:
    b = run.body
    run.patch({"status": "running"})
    run.transition(State.INTAKE, f"idea {b.idea_id} v{b.version}")
    # (clarifying questions plug in here: ask only when an answer could change the verdict)

    run.transition(State.ASSESS)
    t0 = time.monotonic()
    r = run.http.post(
        f"{VALIDATORS_URL}/assess",
        json={
            "run_id": b.run_id,
            "title": b.title,
            "text": b.text,
            "profile": b.profile.model_dump(mode="json"),
        },
        timeout=ASSESS_TIMEOUT,
    )
    r.raise_for_status()
    a = r.json()
    run.llm_calls += int(a.get("llm_calls", 0))
    run.tokens += int(a.get("tokens", 0))
    run.spent_usd += float(a.get("cost_usd", 0.0))
    scores = [DimensionScore.model_validate(s) for s in a["scores"]]
    gates = GateInputs.model_validate(a["gate_inputs"])
    abstained = [s.dimension.value for s in scores if s.abstained]
    run.trace(
        "validators",
        TraceKind.TOOL_CALL,
        "assess",
        b.title,
        f"{len(scores)} scores, {len(a.get('evidence', []))} evidence items, "
        f"abstained: {abstained or 'none'}",
        t0,
        tokens_in=0,
        tokens_out=0,
    )

    run.transition(State.BUDGET)
    why = over_budget(run)
    if why:
        run.transition(State.STOPPED, why)
        run.patch(
            {
                "status": "stopped_budget",
                "spent_usd": run.spent_usd,
                "error": f"stopped: over budget ({why})",
            }
        )
        return State.STOPPED

    # (challenge plugs in here: M8 Skeptic objections, checked by M12, become
    #  accepted_objections on the VerdictRequest)
    run.transition(State.VERDICT)
    req = VerdictRequest(
        idea_id=b.idea_id,
        version=b.version,
        run_id=b.run_id,
        profile=b.profile,
        scores=scores,
        gate_inputs=gates,
        rubrics_version=b.rubrics_version,
    )
    t0 = time.monotonic()
    r = run.http.post(f"{VERDICT_URL}/verdict", json=req.model_dump(mode="json"), timeout=TIMEOUT)
    r.raise_for_status()
    verdict = Verdict.model_validate(r.json())
    # Full input and output, so the decision can be replayed from the trace alone.
    run.trace(
        "verdict_engine",
        TraceKind.DECISION,
        "verdict",
        req.model_dump_json(),
        verdict.model_dump_json(),
        t0,
    )

    run.transition(State.CARD, f"{verdict.verdict.value} {verdict.score}")
    run.patch(
        {"status": "done", "spent_usd": run.spent_usd, "verdict": verdict.model_dump(mode="json")}
    )
    run.transition(State.DONE)
    return State.DONE

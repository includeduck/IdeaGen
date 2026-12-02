"""M3 Orchestrator: Validate, Discover and Challenge as explicit, traced state machines.

Validate (brief 3.2):
    intake -> assess (M9) -> [clarify] -> budget check -> challenge (M8 Skeptic + critic)
           -> verdict (M11) -> card
Discover (brief 3.1):
    gaps (M7) + evidence (M6) -> ideate (M8) -> gap analysis -> debate rounds (Skeptic +
    critic, <= 3; ideas defeated with evidence are dropped) -> [approval] -> validate survivors
    -> ranked ideas with verdict cards
Challenge (U8): re-check one claim against its evidence; if unsupported, remove it and compute
    a new version.

Every transition is a trace record in M13; every verdict decision is recorded with its full
input so ``python -m src.replay <run_id>`` reproduces it. Budgets (model calls, tokens,
dollars) stop a run visibly; Discover asks for approval before going over (U4). A clarifying
question is asked only when the answer can change the verdict (U5).
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any

import httpx
from fastapi import FastAPI, HTTPException, Response
from idea_schemas import (
    AcceptedObjection,
    Dimension,
    DimensionScore,
    EvidenceItem,
    GateInputs,
    StudentProfile,
    TraceKind,
    TraceRecord,
    Verdict,
    VerdictLabel,
    VerdictRequest,
)
from idea_schemas.api.gateway import (
    AnswerRequest,
    ApprovalPrompt,
    ApproveRequest,
    ChallengeOutcome,
    ChallengeResponse,
    ClarifyingQuestion,
    DiscoveredIdea,
    DiscoverResult,
)
from idea_schemas.api.internal import Claim, Health, Ready
from pydantic import BaseModel, Field

from . import critic

log = logging.getLogger("orchestrator")


def _url(var: str, default: str) -> str:
    return os.environ.get(var, default).rstrip("/")


PROFILE_URL = _url("PROFILE_URL", "http://profile:8000")
VERDICT_URL = _url("VERDICT_URL", "http://verdict:8000")
VALIDATORS_URL = _url("VALIDATORS_URL", "http://validators:8000")
AGENTOPS_URL = _url("AGENTOPS_URL", "http://agentops:8000")
IDEATION_URL = _url("IDEATION_URL", "http://ideation:8000")
ANALYST_URL = _url("ANALYST_URL", "http://analyst:8000")
KB_URL = _url("KB_URL", "http://kb:8000")
MAX_LLM_CALLS = int(os.environ.get("RUN_MAX_LLM_CALLS", "40"))
MAX_TOKENS = int(os.environ.get("RUN_MAX_TOKENS", "120000"))
CALLS_PER_VALIDATE = int(os.environ.get("CALLS_PER_VALIDATE", "12"))
"""Model calls one Validate costs (4 scorers -> 6 scores, 3 estimates, 1 Skeptic, retries)."""
USD_PER_CALL = float(os.environ.get("USD_PER_MODEL_CALL", "0"))
CLARIFY_BAND = float(os.environ.get("CLARIFY_BAND", "0.15"))
WAIT_S = float(os.environ.get("USER_WAIT_S", "900"))
MAX_DEBATE_ROUNDS = 3
ASSESS_TIMEOUT = httpx.Timeout(float(os.environ.get("ASSESS_TIMEOUT_S", "600")), connect=3.0)
AGENT_TIMEOUT = httpx.Timeout(300.0, connect=3.0)
TIMEOUT = httpx.Timeout(30.0, connect=3.0)

app = FastAPI(title="IdeaGen M3 Orchestrator", version="0.5.0")
_pool = ThreadPoolExecutor(max_workers=int(os.environ.get("RUN_WORKERS", "4")))


class StartRun(BaseModel):
    """Body of ``POST /runs/{id}/start`` (gateway -> orchestrator, internal)."""

    run_id: str
    kind: str = "validate"
    user_id: str = ""
    idea_id: str | None = None
    version: int | None = None
    title: str = ""
    text: str = ""
    profile: StudentProfile
    budget_usd: Annotated[float, Field(ge=0)]
    rubrics_version: str
    niche: str | None = None
    count: Annotated[int, Field(ge=1, le=6)] = 3


class ChallengeBody(BaseModel):
    """Body of ``POST /challenge`` (gateway -> orchestrator, internal, synchronous)."""

    user_id: str
    idea_id: str
    version: int
    dimension: Dimension
    claim: str


class State(StrEnum):
    INTAKE = "intake"
    ASSESS = "assess"
    CLARIFY = "clarify"
    BUDGET = "budget_check"
    CHALLENGE = "challenge"
    VERDICT = "verdict"
    CARD = "card"
    GAPS = "gaps"
    IDEATE = "ideate"
    DEBATE = "debate"
    APPROVAL = "approval"
    VALIDATE_IDEAS = "validate_ideas"
    RANK = "rank"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped_budget"


# ---------------------------------------------------------------- waiting for the user


@dataclass
class _Wait:
    kind: str
    ref: str
    event: threading.Event = field(default_factory=threading.Event)
    value: Any = None


_waits: dict[str, _Wait] = {}
"""Runs paused for an answer or an approval. In memory: if the orchestrator restarts, a paused
run times out and continues with its defaults (documented limit)."""


@dataclass
class Run:
    body: StartRun
    http: Any
    step: int = 0
    spent_usd: float = 0.0
    llm_calls: int = 0
    tokens: int = 0
    call_limit: int = field(default_factory=lambda: MAX_LLM_CALLS)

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

    def post(self, url: str, body: Any, timeout: Any = TIMEOUT) -> Any:
        r = self.http.post(url, json=body, timeout=timeout)
        r.raise_for_status()
        return r.json()

    def count(self, d: dict[str, Any]) -> None:
        self.llm_calls += int(d.get("llm_calls", 0))
        self.tokens += int(d.get("tokens", 0))
        self.spent_usd += float(d.get("cost_usd", 0.0))  # model cost the agents report

    def wait_for(self, kind: str, ref: str, status: str, pending: dict[str, Any]) -> Any:
        w = _waits[self.body.run_id] = _Wait(kind, ref)
        self.patch({"status": status, "spent_usd": self.spent_usd, **pending})
        answered = w.event.wait(WAIT_S)
        _waits.pop(self.body.run_id, None)
        self.patch({"status": "running", "clear_pending": True})
        return w.value if answered else None


# ---------------------------------------------------------------- probes and control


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
        name: _up(url)
        for name, url in [
            ("profile", PROFILE_URL),
            ("verdict", VERDICT_URL),
            ("validators", VALIDATORS_URL),
            ("ideation", IDEATION_URL),
            ("analyst", ANALYST_URL),
            ("agentops", AGENTOPS_URL),
        ]
    }
    ok = checks["profile"]
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks=checks)


@app.post("/runs/{run_id}/start", status_code=202)
def start(run_id: str, body: StartRun) -> dict[str, str]:
    _pool.submit(run_discover if body.kind == "discover" else run_validate, body)
    return {"run_id": run_id, "status": "queued"}


@app.post("/runs/{run_id}/answer")
def answer(run_id: str, body: AnswerRequest) -> dict[str, str]:
    w = _waits.get(run_id)
    if not w or w.kind != "answer" or w.ref != body.question_id:
        raise HTTPException(status_code=409, detail="this run is not waiting for that answer")
    w.value = body.answer
    w.event.set()
    return {"status": "resumed"}


@app.post("/runs/{run_id}/approve")
def approve(run_id: str, body: ApproveRequest) -> dict[str, str]:
    w = _waits.get(run_id)
    if not w or w.kind != "approval" or w.ref != body.approval_id:
        raise HTTPException(status_code=409, detail="this run is not waiting for that approval")
    w.value = body.approve
    w.event.set()
    return {"status": "resumed"}


def over_budget(run: Run) -> str | None:
    if run.llm_calls > run.call_limit:
        return f"{run.llm_calls} model calls > limit {run.call_limit}"
    if run.tokens > MAX_TOKENS:
        return f"{run.tokens} tokens > limit {MAX_TOKENS}"
    if run.spent_usd > run.body.budget_usd:
        return f"${run.spent_usd:.4f} > budget ${run.body.budget_usd:.2f}"
    return None


def _guarded(fn: Any, body: StartRun, http: Any) -> State:
    with httpx.Client(timeout=TIMEOUT) as default_http:
        run = Run(body, http or default_http)
        try:
            return fn(run)
        except Exception as exc:  # any failure ends the run visibly, never silently
            log.exception("run %s failed", body.run_id)
            run.transition(State.FAILED, f"{type(exc).__name__}: {exc}"[:300])
            try:
                run.patch({"status": "failed", "error": f"{type(exc).__name__}: {exc}"[:500]})
            except Exception:
                log.exception("could not mark run %s failed", body.run_id)
            return State.FAILED


def run_validate(body: StartRun, http: Any = None) -> State:
    return _guarded(_validate, body, http)


def run_discover(body: StartRun, http: Any = None) -> State:
    return _guarded(_discover, body, http)


# ---------------------------------------------------------------- Validate


@dataclass
class Decided:
    verdict: Verdict | None
    stopped: str | None = None
    evidence: list[EvidenceItem] = field(default_factory=list)


def _clarify_hours(run: Run, profile: StudentProfile, gates: GateInputs) -> StudentProfile:
    """Ask only when the answer can change the verdict: the build estimate sits within
    +/-CLARIFY_BAND of the student's hours, so the feasibility gate could go either way."""
    avail, need = profile.available_hours, gates.estimated_build_hours
    if run.body.kind != "validate" or not avail or abs(need - avail) / avail > CLARIFY_BAND:
        return profile
    run.transition(State.CLARIFY, f"estimate {need:g} h vs {avail:g} h available")
    q = ClarifyingQuestion(
        question_id=f"q_hours_{run.step}",
        text=(
            f"We estimate about {need:g} hours to build this, and your profile gives "
            f"{avail:g} hours in total, so the feasibility check is borderline. How many "
            "hours per week can the team really spend?"
        ),
        affects=[Dimension.FEASIBILITY],
    )
    ans = run.wait_for(
        "answer", q.question_id, "waiting_for_answer", {"question": q.model_dump(mode="json")}
    )
    m = re.search(r"\d+(\.\d+)?", ans or "")
    if not m or not 0 < float(m.group(0)) <= 168:
        run.transition(State.CLARIFY, "no usable answer; keeping the profile")
        return profile
    new = profile.model_copy(update={"hours_per_week": float(m.group(0))})
    run.transition(
        State.CLARIFY, f"hours per week {profile.hours_per_week:g} -> {new.hours_per_week:g}"
    )
    return new


def _challenge_step(
    run: Run, idea_text: str, evidence: list[EvidenceItem]
) -> tuple[list[AcceptedObjection], list[AcceptedObjection]]:
    """Skeptic objects with evidence; the critic keeps only objections the evidence supports.
    Returns (accepted, accepted-and-fatal)."""
    if not evidence:
        return [], []
    run.transition(State.CHALLENGE)
    d = run.post(
        f"{IDEATION_URL}/skeptic",
        {
            "run_id": run.body.run_id,
            "idea_text": idea_text,
            "evidence": [e.model_dump(mode="json") for e in evidence],
        },
        AGENT_TIMEOUT,
    )
    run.count(d)
    objections = d.get("result", [])
    if not objections:
        return [], []
    claims = [
        Claim(
            claim_id=f"o{i}",
            text=o["claim"],
            evidence_ids=o["evidence_ids"],
            dimension=o["dimension"],
        )
        for i, o in enumerate(objections)
    ]
    t0 = time.monotonic()
    verdicts, checker = critic.check(run.http, claims, evidence, run.body.run_id)
    ok = {v.claim_id for v in verdicts.results if v.supported}
    accepted = [
        AcceptedObjection(
            dimension=o["dimension"], claim=o["claim"], evidence_ids=o["evidence_ids"]
        )
        for i, o in enumerate(objections)
        if f"o{i}" in ok
    ]
    fatal = [
        a
        for a, o in zip(
            accepted, [o for i, o in enumerate(objections) if f"o{i}" in ok], strict=True
        )
        if o.get("fatal")
    ]
    run.trace(
        "critic",
        TraceKind.TOOL_CALL,
        "check",
        f"{len(claims)} objections",
        f"{len(accepted)} accepted ({len(fatal)} fatal), "
        f"{len(claims) - len(accepted)} discarded ({checker})",
        t0,
    )
    return accepted, fatal


def decide(
    run: Run,
    idea_id: str,
    version: int,
    title: str,
    text: str,
    profile: StudentProfile,
    accepted: list[AcceptedObjection] | None = None,
) -> Decided:
    """assess -> [clarify] -> budget -> challenge -> verdict, for one idea version."""
    run.transition(State.ASSESS, f"{idea_id} v{version}")
    t0 = time.monotonic()
    a = run.post(
        f"{VALIDATORS_URL}/assess",
        {
            "run_id": run.body.run_id,
            "title": title,
            "text": text,
            "profile": profile.model_dump(mode="json"),
        },
        ASSESS_TIMEOUT,
    )
    run.count(a)
    scores = [DimensionScore.model_validate(s) for s in a["scores"]]
    gates = GateInputs.model_validate(a["gate_inputs"])
    evidence = [EvidenceItem.model_validate(e) for e in a.get("evidence", [])]
    abstained = [s.dimension.value for s in scores if s.abstained]
    run.trace(
        "validators",
        TraceKind.TOOL_CALL,
        "assess",
        title,
        f"{len(scores)} scores, {len(evidence)} evidence items, abstained: {abstained or 'none'}",
        t0,
    )

    profile = _clarify_hours(run, profile, gates)

    run.transition(State.BUDGET)
    why = over_budget(run)
    if why:
        return Decided(None, stopped=why)

    if accepted is None:  # Discover already debated its survivors; Validate challenges here
        accepted, _ = _challenge_step(run, f"{title}\n{text}", evidence)

    run.transition(State.VERDICT)
    req = VerdictRequest(
        idea_id=idea_id,
        version=version,
        run_id=run.body.run_id,
        profile=profile,
        scores=scores,
        gate_inputs=gates,
        accepted_objections=accepted,
        rubrics_version=run.body.rubrics_version,
    )
    verdict = _verdict(run, req)
    return Decided(verdict, evidence=evidence)


def _verdict(run: Run, req: VerdictRequest) -> Verdict:
    t0 = time.monotonic()
    verdict = Verdict.model_validate(
        run.post(f"{VERDICT_URL}/verdict", req.model_dump(mode="json"))
    )
    # Full input and output, so the decision can be replayed from the trace alone.
    run.trace(
        "verdict_engine",
        TraceKind.DECISION,
        "verdict",
        req.model_dump_json(),
        verdict.model_dump_json(),
        t0,
    )
    return verdict


def _validate(run: Run) -> State:
    b = run.body
    if not b.idea_id or not b.version:
        raise ValueError("validate needs idea_id and version")
    run.patch({"status": "running"})
    run.transition(State.INTAKE, f"idea {b.idea_id} v{b.version}")
    d = decide(run, b.idea_id, b.version, b.title, b.text, b.profile)
    if d.verdict is None:
        run.transition(State.STOPPED, d.stopped or "")
        run.patch(
            {
                "status": "stopped_budget",
                "spent_usd": run.spent_usd,
                "error": f"stopped: over budget ({d.stopped})",
            }
        )
        return State.STOPPED
    run.transition(State.CARD, f"{d.verdict.verdict.value} {d.verdict.score}")
    run.patch(
        {"status": "done", "spent_usd": run.spent_usd, "verdict": d.verdict.model_dump(mode="json")}
    )
    run.transition(State.DONE)
    return State.DONE


# ---------------------------------------------------------------- Discover

RANK = {
    VerdictLabel.GO: 0,
    VerdictLabel.PIVOT: 1,
    VerdictLabel.NO_GO: 2,
    VerdictLabel.INSUFFICIENT_EVIDENCE: 3,
}


def _norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def _discover(run: Run) -> State:
    b = run.body
    run.patch({"status": "running"})
    run.transition(State.GAPS, f"niche {b.niche or 'any'}")
    t0 = time.monotonic()
    gaps = run.http.get(f"{ANALYST_URL}/gaps", params={"top": 10}, timeout=TIMEOUT).json()
    if b.niche:
        wish = set(re.findall(r"[a-z]{3,}", b.niche.lower()))
        gaps = [g for g in gaps if wish & set(g["name"].lower().replace("/", " ").split())] or gaps
    query = " ".join(filter(None, [b.niche, *b.profile.interests, "problem users complain about"]))
    ev = [
        EvidenceItem.model_validate(x)
        for x in run.post(f"{KB_URL}/search", {"query": query, "top_k": 12, "run_id": b.run_id})[
            "items"
        ]
    ]
    gap_ids = [i for g in gaps[:6] for i in g.get("gap_evidence", [])[:2]]
    if gap_ids:
        resp = run.http.get(
            f"{KB_URL}/evidence", params={"ids": ",".join(gap_ids)}, timeout=TIMEOUT
        )
        if resp.status_code == 200:
            ev += [EvidenceItem.model_validate(x) for x in resp.json()]
    ev = list({e.evidence_id: e for e in ev}.values())
    run.trace(
        "analyst",
        TraceKind.TOOL_CALL,
        "gaps+search",
        query,
        f"{len(gaps)} gaps, {len(ev)} evidence items",
        t0,
    )

    survivors: list[dict[str, Any]] = []
    seen: set[str] = set()  # normalised titles already debated (kept or dropped)
    dropped: list[str] = []
    want = b.count
    for rnd in range(1, MAX_DEBATE_ROUNDS + 1):
        need = want - len(survivors)
        if need <= 0:
            break
        run.transition(State.IDEATE, f"round {rnd}: {need} ideas")
        d = run.post(
            f"{IDEATION_URL}/ideate",
            {
                "run_id": b.run_id,
                "profile": b.profile.model_dump(mode="json"),
                "niche": b.niche,
                "count": need,
                "gaps": gaps[:8],
                "evidence": [e.model_dump(mode="json") for e in ev],
            },
            AGENT_TIMEOUT,
        )
        run.count(d)
        ideas = [i for i in d.get("result", []) if _norm(i["title"]) not in seen]
        seen.update(_norm(i["title"]) for i in ideas)
        if not ideas:  # the Ideator only repeated itself: stop instead of looping
            break
        run.transition(State.DEBATE, f"round {rnd}: {len(ideas)} ideas")
        for idea in ideas:
            if rnd == 1:
                g = run.post(
                    f"{IDEATION_URL}/gaps",
                    {
                        "run_id": b.run_id,
                        "idea": idea,
                        "evidence": [e.model_dump(mode="json") for e in ev],
                    },
                    AGENT_TIMEOUT,
                )
                run.count(g)
                idea = g.get("result", idea)
            text = f"{idea['title']}: {idea['one_liner']}\n{idea.get('details', '')}"
            accepted, fatal = _challenge_step(run, text, ev)
            idea["_accepted"] = [a.model_dump(mode="json") for a in accepted]
            if fatal:
                dropped.append(
                    f"{idea['title']}: {fatal[0].claim} ({', '.join(fatal[0].evidence_ids)})"
                )
            else:
                survivors.append(idea)
            if over_budget(run):
                break
        if over_budget(run):
            break

    survivors = survivors[:want]
    est = len(survivors) * CALLS_PER_VALIDATE
    remaining = run.call_limit - run.llm_calls
    if est > remaining:
        prompt = ApprovalPrompt(
            approval_id=f"ap_{run.step}",
            action=f"Validate {len(survivors)} ideas in depth (about {est} more model calls)",
            estimated_cost_usd=est * USD_PER_CALL,
            spent_usd=run.spent_usd,
            budget_usd=b.budget_usd,
            message=(
                f"This run has used {run.llm_calls} of {run.call_limit} model calls. "
                f"Validating the surviving ideas needs about {est} more. Continue?"
            ),
        )
        run.transition(State.APPROVAL, prompt.action)
        ok = run.wait_for(
            "approval",
            prompt.approval_id,
            "waiting_for_approval",
            {"approval": prompt.model_dump(mode="json")},
        )
        if ok:
            run.call_limit = run.llm_calls + est + CALLS_PER_VALIDATE
            run.transition(State.APPROVAL, f"approved: limit {run.call_limit}")
        else:
            run.transition(State.STOPPED, "declined" if ok is False else "no answer")
            run.patch(
                {
                    "status": "stopped_budget",
                    "spent_usd": run.spent_usd,
                    "discover": DiscoverResult(ideas=[], dropped=dropped).model_dump(mode="json"),
                    "error": "stopped before validating ideas: approval declined or expired",
                }
            )
            return State.STOPPED

    results: list[tuple[dict[str, Any], str, Verdict]] = []
    why = over_budget(run)  # the debate itself may have used the budget (approval only lifts calls)
    if why:
        return _stop_discover(run, why, results, dropped)

    run.transition(State.VALIDATE_IDEAS, f"{len(survivors)} ideas")
    for idea in survivors:
        why = over_budget(run)
        if why:  # never start another M9 assessment once the run is over budget
            return _stop_discover(run, why, results, dropped)
        ref = run.post(
            f"{PROFILE_URL}/ideas",
            {
                "user_id": b.user_id,
                "title": idea["title"][:200],
                "origin": "generated",
                "text": f"{idea['one_liner']}\n{idea.get('details', '')}".strip(),
            },
        )
        dec = decide(
            run,
            ref["idea_id"],
            ref["version"],
            idea["title"],
            f"{idea['one_liner']}\n{idea.get('details', '')}",
            b.profile,
        )
        if dec.verdict is None:  # this assessment went over budget: stop the whole run here
            dropped.append(f"{idea['title']}: not validated ({dec.stopped})")
            return _stop_discover(run, dec.stopped or "over budget", results, dropped)
        run.patch({"verdict": dec.verdict.model_dump(mode="json")})  # store this idea's card
        results.append((idea, ref["idea_id"], dec.verdict))

    run.transition(State.RANK)
    out = _discover_result(run, results, dropped)
    run.patch(
        {"status": "done", "spent_usd": run.spent_usd, "discover": out.model_dump(mode="json")}
    )
    run.transition(State.DONE, f"{len(results)} ideas, {len(dropped)} dropped")
    return State.DONE


def _discover_result(
    run: Run, results: list[tuple[dict[str, Any], str, Verdict]], dropped: list[str]
) -> DiscoverResult:
    ranked = sorted(results, key=lambda x: (RANK[x[2].verdict], -(x[2].score or 0)))
    return DiscoverResult(
        ideas=[
            DiscoveredIdea(
                rank=i + 1,
                idea_id=iid,
                title=idea["title"][:200],
                one_liner=idea["one_liner"],
                niche=idea.get("niche") or (run.body.niche or ""),
                gap_evidence_ids=idea["gap_evidence_ids"],
                reason=idea.get("reason") or "",
                verdict=v,
            )
            for i, (idea, iid, v) in enumerate(ranked)
        ],
        dropped=dropped,
    )


def _stop_discover(
    run: Run, why: str, results: list[tuple[dict[str, Any], str, Verdict]], dropped: list[str]
) -> State:
    """Over budget: end the run visibly, keeping the ideas already validated (ranked)."""
    run.transition(State.STOPPED, why)
    run.patch(
        {
            "status": "stopped_budget",
            "spent_usd": run.spent_usd,
            "discover": _discover_result(run, results, dropped).model_dump(mode="json"),
            "error": f"stopped: over budget ({why}); {len(results)} ideas validated before it",
        }
    )
    return State.STOPPED


# ---------------------------------------------------------------- Challenge (U8)


@app.post("/challenge")
def challenge(body: ChallengeBody) -> ChallengeResponse:
    with httpx.Client(timeout=TIMEOUT) as http:
        return do_challenge(body, http)


def do_challenge(body: ChallengeBody, http: Any) -> ChallengeResponse:
    versions = http.get(f"{PROFILE_URL}/ideas/{body.idea_id}/versions", timeout=TIMEOUT).json()
    ver = next((v for v in versions if v["version"] == body.version), None)
    if not ver or not ver.get("verdict"):
        raise HTTPException(status_code=404, detail="no verdict for that idea version")
    verdict = Verdict.model_validate(ver["verdict"])
    trace = http.get(f"{AGENTOPS_URL}/runs/{verdict.run_id}/trace", timeout=TIMEOUT)
    req = None
    if trace.status_code == 200:
        for rec in reversed(trace.json()["records"]):
            if rec["tool"] == "verdict" and rec["kind"] == "decision":
                cand = VerdictRequest.model_validate_json(rec["input"])
                if cand.idea_id == body.idea_id and cand.version == body.version:
                    req = cand
                    break
    if req is None:
        raise HTTPException(status_code=409, detail="the decision for this verdict is not traced")
    score = next(s for s in req.scores if s.dimension == body.dimension)
    ids = score.evidence_ids
    ev = []
    if ids:
        r = http.get(f"{KB_URL}/evidence", params={"ids": ",".join(ids)}, timeout=TIMEOUT)
        ev = [EvidenceItem.model_validate(x) for x in r.json()] if r.status_code == 200 else []
    res, checker = critic.check(
        http,
        [Claim(claim_id="c0", text=body.claim, evidence_ids=ids, dimension=body.dimension)],
        ev,
        verdict.run_id,
    )
    v0 = res.results[0]
    if v0.supported:
        return ChallengeResponse(
            outcome=ChallengeOutcome.DEFENDED,
            reason=f"{v0.reason} (checked by {checker})",
            evidence_ids=ids,
            verdict=verdict,
        )

    # Unsupported: remove the claim (that score abstains) and compute a new version.
    new_ref = http.post(
        f"{PROFILE_URL}/ideas/{body.idea_id}/versions",
        json={
            "text": ver["text"],
            "change_note": f"challenge removed the {body.dimension.value} claim: {v0.reason}",
        },
        timeout=TIMEOUT,
    ).json()
    run_rec = http.post(
        f"{PROFILE_URL}/runs",
        json={
            "user_id": body.user_id,
            "kind": "validate",
            "idea_id": body.idea_id,
            "version": new_ref["version"],
            "budget_usd": 0,
            "rubrics_version": req.rubrics_version,
            "profile_version": req.profile.profile_version,
            "request": {"challenge": body.model_dump(mode="json")},
        },
        timeout=TIMEOUT,
    ).json()
    scores = [
        s
        if s.dimension != body.dimension
        else s.model_copy(
            update={
                "score": None,
                "confidence": 0.0,
                "evidence_ids": [],
                "abstained": True,
                "abstain_reason": f"claim removed after challenge: {v0.reason}",
            }
        )
        for s in req.scores
    ]
    new_req = req.model_copy(
        update={"version": new_ref["version"], "run_id": run_rec["run_id"], "scores": scores}
    )
    sr = StartRun(
        run_id=run_rec["run_id"],
        kind="challenge",
        user_id=body.user_id,
        idea_id=body.idea_id,
        version=new_ref["version"],
        profile=req.profile,
        budget_usd=0,
        rubrics_version=req.rubrics_version,
    )
    run = Run(sr, http)
    run.transition(State.CHALLENGE, f"{body.dimension.value} claim removed ({checker})")
    new_v = _verdict(run, new_req)
    run.patch({"status": "done", "verdict": new_v.model_dump(mode="json")})
    run.transition(State.DONE)
    return ChallengeResponse(
        outcome=ChallengeOutcome.REMOVED,
        reason=f"{v0.reason} (checked by {checker})",
        evidence_ids=ids,
        verdict=new_v,
    )

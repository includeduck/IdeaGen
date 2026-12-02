"""M1 API Gateway: the only entrance to the system (guide 3).

Day 2 scope: auth, profile, validate, run status + SSE (status-level events), ideas, versions,
metrics. Discover, answer, approve, challenge, what-if and compare return 501 until their
workflows exist (plan Days 4-5).
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Iterator
from typing import Annotated, Any

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from idea_schemas import EvidenceItem, StudentProfile
from idea_schemas.api.gateway import (
    EventType,
    IdeaSummary,
    IdeaVersionOut,
    LoginRequest,
    ProfileUpdate,
    RegisterRequest,
    Run,
    RunCreated,
    RunEvent,
    RunStatus,
    TokenResponse,
    ValidateRequest,
)
from idea_schemas.api.internal import Health, Ready
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.routing import Match

from . import auth, ratelimit
from .auth import UserId
from .clients import agentops, kb, orchestrator, profile

RUN_BUDGET_USD = float(os.environ.get("RUN_BUDGET_USD", "0.15"))
RUBRICS_VERSION = os.environ.get("RUBRICS_VERSION", "r1")
SSE_POLL_S = float(os.environ.get("SSE_POLL_S", "1.0"))
SSE_MAX_S = float(os.environ.get("SSE_MAX_S", "300"))
TERMINAL = {RunStatus.DONE, RunStatus.FAILED, RunStatus.STOPPED_BUDGET}

app = FastAPI(title="IdeaGen API Gateway", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in os.environ.get("CORS_ORIGINS", "").split(",") if o],
    allow_methods=["*"],
    allow_headers=["*"],
)

REQUESTS = Counter("gateway_requests_total", "Requests", ["route", "method", "status"])
LATENCY = Histogram("gateway_request_seconds", "Request latency", ["route"])
RUNS_STARTED = Counter("gateway_runs_started_total", "Runs started", ["kind"])


def _route(request: Request) -> str:
    for r in app.router.routes:
        if r.matches(request.scope)[0] == Match.FULL:
            return getattr(r, "path", "?")
    return "unmatched"


@app.middleware("http")
async def _limits_and_metrics(request: Request, call_next: Callable[..., Any]) -> Any:
    route = _route(request)
    if route not in ("/health", "/ready", "/metrics"):
        ok, wait = ratelimit.general.allow(ratelimit.client_key(request))
        if not ok:
            REQUESTS.labels(route, request.method, "429").inc()
            return JSONResponse(
                {"error": "rate_limited", "detail": "too many requests"},
                status_code=429,
                headers={"Retry-After": str(max(1, int(wait + 0.999)))},
            )
    start = time.perf_counter()
    response = await call_next(request)
    LATENCY.labels(route).observe(time.perf_counter() - start)
    REQUESTS.labels(route, request.method, str(response.status_code)).inc()
    return response


@app.exception_handler(HTTPException)
def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
    code = {401: "unauthorized", 404: "not_found", 409: "conflict", 429: "rate_limited"}
    return JSONResponse(
        {"error": code.get(exc.status_code, "error"), "detail": exc.detail},
        status_code=exc.status_code,
        headers=exc.headers,
    )


# ---------------------------------------------------------------- probes and metrics


@app.get("/health")
def health() -> Health:
    return Health(service="gateway", version=app.version)


@app.get("/ready")
def ready(response: Response) -> Ready:
    """Ready = can serve requests: JWT secret present and M2 reachable (needed by every route).
    The orchestrator is reported but not required, so one unhealthy downstream does not take
    the whole API out of the load balancer; run endpoints return 503 instead."""
    checks = {"profile": profile.ready(), "orchestrator": orchestrator.ready()}
    try:
        auth._secret()
        checks["jwt_secret"] = True
    except RuntimeError:
        checks["jwt_secret"] = False
    ok = checks["jwt_secret"] and checks["profile"]
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks=checks)


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------- auth (U1)


@app.post("/auth/register", status_code=201)
def register(body: RegisterRequest) -> TokenResponse:
    user = profile.json(
        "POST",
        "/users",
        json={"email": body.email, "password_hash": auth.hash_password(body.password)},
    )
    return TokenResponse(
        access_token=auth.issue_token(user["id"]), expires_in=auth.TOKEN_TTL_S, user_id=user["id"]
    )


@app.post("/auth/login")
def login(body: LoginRequest) -> TokenResponse:
    r = profile.call("POST", "/users/lookup", json={"email": body.email})
    if r.status_code != 200 or not auth.verify_password(r.json()["password_hash"], body.password):
        raise HTTPException(status_code=401, detail="wrong email or password")
    uid = r.json()["id"]
    return TokenResponse(
        access_token=auth.issue_token(uid), expires_in=auth.TOKEN_TTL_S, user_id=uid
    )


# ---------------------------------------------------------------- profile (U1)


@app.get("/profile")
def get_profile(uid: UserId) -> StudentProfile:
    return StudentProfile.model_validate(profile.json("GET", f"/profiles/{uid}"))


@app.put("/profile")
def put_profile(body: ProfileUpdate, uid: UserId) -> StudentProfile:
    return StudentProfile.model_validate(
        profile.json("PUT", f"/profiles/{uid}", json=body.model_dump(mode="json"))
    )


# ---------------------------------------------------------------- runs (U2-U5)


def _own_idea(idea_id: str, uid: str) -> None:
    if profile.json("GET", f"/ideas/{idea_id}/owner")["user_id"] != uid:
        raise HTTPException(status_code=404, detail="idea not found")


def _own_run(run_id: str, uid: str) -> None:
    if profile.json("GET", f"/runs/{run_id}/owner")["user_id"] != uid:
        raise HTTPException(status_code=404, detail="run not found")


@app.post("/validate", status_code=202)
def validate(body: ValidateRequest, uid: UserId) -> RunCreated:
    ratelimit.enforce(ratelimit.runs, uid)
    r = profile.call("GET", f"/profiles/{uid}")
    if r.status_code == 404:
        raise HTTPException(status_code=409, detail="save your profile before validating an idea")
    student = StudentProfile.model_validate(r.json())
    text = f"{body.title}\n\n{body.description}"
    if body.idea_id:
        _own_idea(body.idea_id, uid)
        ref = profile.json(
            "POST", f"/ideas/{body.idea_id}/versions", json={"text": text, "change_note": ""}
        )
    else:
        ref = profile.json(
            "POST",
            "/ideas",
            json={"user_id": uid, "title": body.title, "origin": "own", "text": text},
        )
    run = profile.json(
        "POST",
        "/runs",
        json={
            "user_id": uid,
            "kind": "validate",
            "idea_id": ref["idea_id"],
            "version": ref["version"],
            "budget_usd": RUN_BUDGET_USD,
            "profile_version": student.profile_version,
            "rubrics_version": RUBRICS_VERSION,
            "request": body.model_dump(mode="json"),
        },
    )
    orchestrator.json(
        "POST",
        f"/runs/{run['run_id']}/start",
        ok=(200, 202),
        json={
            "run_id": run["run_id"],
            "kind": "validate",
            "idea_id": ref["idea_id"],
            "version": ref["version"],
            "title": body.title,
            "text": text,
            "profile": student.model_dump(mode="json"),
            "budget_usd": RUN_BUDGET_USD,
            "rubrics_version": RUBRICS_VERSION,
        },
    )
    RUNS_STARTED.labels("validate").inc()
    return RunCreated(run_id=run["run_id"], status=RunStatus.QUEUED)


@app.get("/runs/{run_id}")
def get_run(run_id: str, uid: UserId) -> Run:
    _own_run(run_id, uid)
    return Run.model_validate(profile.json("GET", f"/runs/{run_id}"))


def _sse_user(request: Request, access_token: Annotated[str | None, Query()] = None) -> str:
    """EventSource cannot send headers, so the stream also accepts ``?access_token=``."""
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else access_token
    if not token:
        raise HTTPException(status_code=401, detail="missing token")
    try:
        return str(jwt.decode(token, auth._secret(), algorithms=["HS256"])["sub"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="invalid or expired token") from exc


@app.get("/runs/{run_id}/events")
def run_events(
    run_id: str,
    request: Request,
    uid: Annotated[str, Depends(_sse_user)],
) -> StreamingResponse:
    """Live run progress (U3): status changes, then every agent step, tool call and model call
    from the run's M13 trace (with cumulative spend), the verdict, and run_finished."""
    _own_run(run_id, uid)
    last_id = request.headers.get("last-event-id")
    start_seq = int(last_id) + 1 if last_id and last_id.isdigit() else 0

    def stream() -> Iterator[str]:
        seq, last_status, deadline = 0, None, time.monotonic() + SSE_MAX_S
        traced, spent = 0, 0.0
        while time.monotonic() < deadline:
            run = Run.model_validate(profile.json("GET", f"/runs/{run_id}"))
            events: list[RunEvent] = []
            now = run.updated_at
            if last_status is None:
                events.append(_ev(run, seq, EventType.RUN_STARTED, now, "run accepted"))
            if run.status != last_status:
                kind = {
                    RunStatus.WAITING_FOR_ANSWER: EventType.QUESTION,
                    RunStatus.WAITING_FOR_APPROVAL: EventType.APPROVAL_REQUIRED,
                    RunStatus.FAILED: EventType.ERROR,
                }.get(run.status, EventType.DECISION)
                ev = _ev(run, seq + len(events), kind, now, f"status: {run.status.value}")
                ev.question, ev.approval = run.pending_question, run.pending_approval
                events.append(ev)
                last_status = run.status
            new, traced, spent = _trace_events(run, traced, spent, seq + len(events))
            events.extend(new)
            if run.status in TERMINAL:
                if run.verdict is not None:
                    v = _ev(run, seq + len(events), EventType.VERDICT, now, "verdict ready")
                    v.verdict = run.verdict
                    events.append(v)
                events.append(_ev(run, seq + len(events), EventType.RUN_FINISHED, now, "done"))
            for ev in events:
                if ev.seq >= start_seq:
                    yield f"id: {ev.seq}\nevent: {ev.type.value}\ndata: {ev.model_dump_json()}\n\n"
            seq += len(events)
            if run.status in TERMINAL:
                return
            time.sleep(SSE_POLL_S)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


_KIND = {
    "tool_call": EventType.TOOL_CALL,
    "llm_call": EventType.LLM_CALL,
    "decision": EventType.DECISION,
}


def _trace_events(run: Run, seen: int, spent: float, seq: int) -> tuple[list[RunEvent], int, float]:
    """New M13 trace records for this run as RunEvents. Best effort: no trace, no events."""
    try:
        r = agentops.call("GET", f"/runs/{run.run_id}/trace")
    except HTTPException:  # M13 down: the stream still shows status changes
        return [], seen, spent
    if r.status_code != 200:
        return [], seen, spent
    records = r.json().get("records", [])
    out: list[RunEvent] = []
    for rec in records[seen:]:
        spent += float(rec.get("cost_usd") or 0)
        state = rec.get("tool") == "state"
        kind = EventType.AGENT_STARTED if state else _KIND.get(rec["kind"], EventType.DECISION)
        msg = (
            rec.get("output", "")
            if state
            else (
                f"{rec.get('tool') or rec['kind']}: {(rec.get('output') or '')[:160]}"
                + (
                    f" ({rec.get('tokens_in', 0) + rec.get('tokens_out', 0)} tokens)"
                    if rec["kind"] == "llm_call"
                    else ""
                )
                + (f" [error: {rec['error']}]" if rec.get("error") else "")
            )
        )
        ev = _ev(run, seq + len(out), kind, rec["ts"], msg[:300])
        ev.agent, ev.tool = rec["agent"], rec.get("tool")
        ev.step_cost_usd, ev.spent_usd = float(rec.get("cost_usd") or 0), round(spent, 6)
        out.append(ev)
    return out, len(records), spent


def _ev(run: Run, seq: int, kind: EventType, ts: Any, msg: str) -> RunEvent:
    return RunEvent(
        run_id=run.run_id,
        seq=seq,
        type=kind,
        ts=ts,
        message=msg,
        spent_usd=run.spent_usd,
        budget_usd=run.budget_usd,
        status=run.status,
    )


# ---------------------------------------------------------------- evidence links (U6)


EVIDENCE_ID = re.compile(r"^card_[A-Za-z0-9]+#c\d+$")


@app.get("/evidence")
def get_evidence(ids: Annotated[str, Query(max_length=4000)], uid: UserId) -> list[EvidenceItem]:
    """Resolve citation ids on a verdict card to their quote, source and URL (asks M6).
    Unknown ids are left out; the card shows them without a link."""
    wanted = [i.strip() for i in ids.split(",") if i.strip()]
    if not wanted or len(wanted) > 50 or not all(EVIDENCE_ID.match(i) for i in wanted):
        raise HTTPException(status_code=422, detail="ids: 1-50 citation ids like card_8f21#c2")
    return [
        EvidenceItem.model_validate(x)
        for x in kb.json("GET", "/evidence", params={"ids": ",".join(wanted)})
    ]


# ---------------------------------------------------------------- history (U9)


@app.get("/ideas")
def list_ideas(uid: UserId) -> list[IdeaSummary]:
    data = profile.json("GET", "/ideas", params={"user_id": uid})
    return [IdeaSummary.model_validate(x) for x in data]


@app.get("/ideas/{idea_id}/versions")
def list_versions(idea_id: str, uid: UserId) -> list[IdeaVersionOut]:
    _own_idea(idea_id, uid)
    return [
        IdeaVersionOut.model_validate(x) for x in profile.json("GET", f"/ideas/{idea_id}/versions")
    ]


# ---------------------------------------------------------------- not built yet


def _later(day: str) -> Callable[..., JSONResponse]:
    def handler(uid: UserId) -> JSONResponse:
        return JSONResponse(
            {"error": "not_implemented", "detail": f"arrives on {day} (see the plan)"},
            status_code=501,
        )

    return handler


for _path, _day in [
    ("/discover", "Day 5"),
    ("/runs/{run_id}/answer", "Day 4"),
    ("/runs/{run_id}/approve", "Day 4"),
    ("/ideas/{idea_id}/challenge", "Day 4"),
    ("/ideas/{idea_id}/whatif", "Day 5"),
]:
    app.add_api_route(_path, _later(_day), methods=["POST"], include_in_schema=False)
app.add_api_route("/compare", _later("Day 5"), methods=["GET"], include_in_schema=False)

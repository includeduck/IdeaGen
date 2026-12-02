"""M13 AgenticOps: trace store, run summaries and metrics (guide 7).

Every agent step, tool call and model call is POSTed here as a TraceRecord. Records are appended
to ``$TRACES_DIR/<run_id>.jsonl`` (a PVC in the cluster) and counted in Prometheus metrics:
cost per agent, tokens, latency, fallbacks, errors, blocked injections and cache hits.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Response
from idea_schemas import TraceKind, TraceRecord
from idea_schemas.api.internal import Health, Ready, RunTrace
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

TRACES_DIR = Path(os.environ.get("TRACES_DIR", "/traces"))
RUN_ID = re.compile(r"^run_[A-Za-z0-9]+$")
_lock = threading.Lock()

app = FastAPI(title="IdeaGen M13 AgenticOps", version="0.4.0")

STEPS = Counter("agent_steps_total", "Trace records", ["agent", "kind"])
TOKENS = Counter("agent_tokens_total", "Tokens", ["agent", "direction"])
COST = Counter("agent_cost_usd_total", "Cost in USD", ["agent"])
LATENCY = Histogram(
    "agent_step_seconds",
    "Step latency",
    ["agent", "kind"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120),
)
FALLBACKS = Counter("agent_fallbacks_total", "Model fallbacks", ["agent"])
ERRORS = Counter("agent_errors_total", "Steps that ended in an error", ["agent"])
INJECTIONS = Counter("agent_blocked_injections_total", "Blocked prompt injections", ["agent"])
CACHE_HITS = Counter("agent_cache_hits_total", "Cache hits", ["agent"])
RUNS = Counter("runs_finished_total", "Runs that reached a final decision", ["verdict"])


def _path(run_id: str) -> Path:
    if not RUN_ID.match(run_id):
        raise HTTPException(status_code=422, detail="bad run id")
    return TRACES_DIR / f"{run_id}.jsonl"


@app.get("/health")
def health() -> Health:
    return Health(service="agentops", version=app.version)


@app.get("/ready")
def ready(response: Response) -> Ready:
    try:
        TRACES_DIR.mkdir(parents=True, exist_ok=True)
        probe = TRACES_DIR / ".ready"
        probe.write_text("ok")
        ok = True
    except OSError:
        ok = False
    if not ok:
        response.status_code = 503
    return Ready(ready=ok, checks={"trace_volume": ok})


@app.post("/trace", status_code=202)
def post_trace(rec: TraceRecord) -> dict[str, str]:
    line = rec.model_dump_json() + "\n"
    with _lock, _path(rec.run_id).open("a", encoding="utf-8") as f:
        f.write(line)
    a, k = rec.agent, rec.kind.value
    STEPS.labels(a, k).inc()
    TOKENS.labels(a, "in").inc(rec.tokens_in)
    TOKENS.labels(a, "out").inc(rec.tokens_out)
    COST.labels(a).inc(rec.cost_usd)
    LATENCY.labels(a, k).observe(rec.latency_ms / 1000)
    if rec.fallback:
        FALLBACKS.labels(a).inc()
    if rec.error:
        ERRORS.labels(a).inc()
    if rec.blocked_injection:
        INJECTIONS.labels(a).inc()
    if rec.cache_hit:
        CACHE_HITS.labels(a).inc()
    if rec.kind is TraceKind.DECISION and rec.agent == "verdict_engine" and rec.tool == "verdict":
        RUNS.labels(_verdict_label(rec.output)).inc()
    return {"status": "stored"}


def _verdict_label(output: str) -> str:
    try:
        return str(json.loads(output).get("verdict", "unknown"))
    except (json.JSONDecodeError, AttributeError):
        return "unknown"


def read_trace(run_id: str) -> list[TraceRecord]:
    p = _path(run_id)
    if not p.exists():
        raise HTTPException(status_code=404, detail="no trace for this run")
    recs = [TraceRecord.model_validate_json(x) for x in p.read_text("utf-8").splitlines() if x]
    return sorted(recs, key=lambda r: (r.ts, r.step_id))


@app.get("/runs/{run_id}/trace")
def get_trace(run_id: str) -> RunTrace:
    recs = read_trace(run_id)
    return RunTrace(
        run_id=run_id,
        records=recs,
        total_cost_usd=round(sum(r.cost_usd for r in recs), 6),
        total_latency_ms=sum(r.latency_ms for r in recs),
    )


@app.get("/runs")
def list_runs(limit: Annotated[int, Query(ge=1, le=200)] = 20) -> list[dict[str, Any]]:
    """Most recent runs with step counts, tokens, cost and errors (dashboard table)."""
    if not TRACES_DIR.exists():
        return []
    files = sorted(TRACES_DIR.glob("run_*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in files[:limit]:
        recs = [json.loads(x) for x in p.read_text("utf-8").splitlines() if x]
        out.append(
            {
                "run_id": p.stem,
                "steps": len(recs),
                "llm_calls": sum(r["kind"] == "llm_call" for r in recs),
                "tokens": sum(r["tokens_in"] + r["tokens_out"] for r in recs),
                "cost_usd": round(sum(r["cost_usd"] for r in recs), 6),
                "fallbacks": sum(bool(r.get("fallback")) for r in recs),
                "errors": sum(bool(r.get("error")) for r in recs),
                "last_ts": max((r["ts"] for r in recs), default=None),
            }
        )
    return out


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

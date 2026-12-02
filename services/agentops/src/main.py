"""M13 AgenticOps: trace store, run summaries and metrics (guide 7).

Every agent step, tool call and model call is POSTed here as a TraceRecord. Records are appended
to ``$TRACES_DIR/<run_id>.jsonl`` (a PVC in the cluster) and counted in Prometheus metrics:
cost per agent, tokens, latency, fallbacks, errors, blocked injections and cache hits.
"""

from __future__ import annotations

import html
import json
import os
import re
import threading
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Query, Response
from fastapi.responses import HTMLResponse
from idea_schemas import TraceKind, TraceRecord
from idea_schemas.api.internal import Health, Ready, RunTrace
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

TRACES_DIR = Path(os.environ.get("TRACES_DIR", "/traces"))
RUN_ID = re.compile(r"^run_[A-Za-z0-9]+$")
_lock = threading.Lock()

app = FastAPI(title="IdeaGen M13 AgenticOps", version="0.5.0")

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


# ---------------------------------------------------------------- evaluation reports (nightly Job)


def _eval_dir() -> Path:
    return TRACES_DIR / "eval"


@app.post("/eval/reports", status_code=201)
def post_eval_report(report: Annotated[dict[str, Any], Body()]) -> dict[str, str]:
    """Stored by the nightly harness (services/eval); one JSON file per run."""
    ts = str(report.get("ts", ""))
    name = re.sub(r"[^0-9T]", "", ts)[:15]
    if not name:
        raise HTTPException(status_code=422, detail="report needs a ts")
    d = _eval_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.json").write_text(json.dumps(report), encoding="utf-8")
    EVAL_OK.set(1 if report.get("ok") else 0)
    return {"stored": name}


def eval_reports(limit: int) -> list[dict[str, Any]]:
    d = _eval_dir()
    if not d.exists():
        return []
    files = sorted(d.glob("*.json"), reverse=True)[:limit]
    return [json.loads(f.read_text("utf-8")) for f in files]


@app.get("/eval/reports")
def get_eval_reports(limit: Annotated[int, Query(ge=1, le=100)] = 10) -> list[dict[str, Any]]:
    """Newest first."""
    return eval_reports(limit)


EVAL_OK = Gauge("eval_last_ok", "1 if the last nightly evaluation passed")


def _esc(x: Any) -> str:
    return html.escape(str(x))


def _badge(ok: Any) -> str:
    return '<b class="ok">PASS</b>' if ok else '<b class="bad">FAIL</b>'


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> str:
    """Operator page: latest evaluation, its history, and recent runs. No scripts, no CDN."""
    reports = eval_reports(30)
    runs = list_runs(20)
    parts = [
        "<!doctype html><meta charset=utf-8><title>IdeaGen ops</title><style>"
        "body{font:14px system-ui;margin:24px;max-width:1100px;color:#222}"
        "table{border-collapse:collapse;margin:8px 0 20px}td,th{border:1px solid #ccc;"
        "padding:3px 8px;text-align:right}th{background:#f4f4f4}td:first-child{text-align:left}"
        ".ok{color:#17702f}.bad{color:#b3261e}.warn{color:#8a5a00}</style>",
        "<h1>IdeaGen operations</h1>",
    ]
    if not reports:
        parts.append(
            "<p>No evaluation has run yet (nightly Jenkins, or scripts/check_eval.sh).</p>"
        )
    else:
        r = reports[0]
        parts.append(f"<h2>Latest evaluation {_esc(r.get('ts'))} {_badge(r.get('ok'))}</h2>")
        ret, ver, rep = r.get("retrieval", {}), r.get("verdict", {}), r.get("replay", {})
        if "metrics" in ret:
            parts.append(
                "<h3>Retrieval " + _badge(ret.get("ok")) + "</h3><table><tr><th>metric</th>"
                "<th>now</th><th>baseline</th></tr>"
                + "".join(
                    f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td>"
                    f"<td>{_esc(ret.get('baseline', {}).get(k))}</td></tr>"
                    for k, v in ret["metrics"].items()
                )
                + "</table>"
            )
        if "confusion" in ver:
            c = ver["confusion"]
            labels = list(c["matrix"])
            parts.append(
                f"<h3>Verdict vs human labels {_badge(ver.get('ok'))}</h3>"
                f"<p>{_esc(ver['labelled'])} of {_esc(ver['cases'])} cases labelled; accuracy "
                f"{_esc(c['accuracy'])}, macro-F1 {_esc(c['macro_f1'])}. "
                f"{_esc(ver.get('note') or '')}</p><table><tr><th>human (rows) / engine</th>"
                + "".join(f"<th>{_esc(x)}</th>" for x in labels)
                + "</tr>"
                + "".join(
                    f"<tr><td>{_esc(h)}</td>"
                    + "".join(f"<td>{c['matrix'][h][e]}</td>" for e in labels)
                    + "</tr>"
                    for h in labels
                )
                + "</table>"
            )
        if "replayed" in rep:
            parts.append(
                f"<h3>Replay {_badge(rep.get('ok'))}</h3><p>{_esc(rep['replayed'])} recorded "
                f"decisions re-run; {len(rep.get('mismatches', []))} differ.</p>"
            )
        warns = r.get("drift", {}).get("warnings", [])
        parts.append(
            "<h3>Drift</h3>"
            + (
                "<ul>" + "".join(f'<li class="warn">{_esc(w)}</li>' for w in warns) + "</ul>"
                if warns
                else "<p>No drift warnings.</p>"
            )
        )
        parts.append(
            "<h2>History</h2><table><tr><th>when</th><th>result</th><th>recall@5</th>"
            "<th>MRR@10</th><th>verdict accuracy</th><th>labelled</th><th>replay diffs</th></tr>"
            + "".join(
                f"<tr><td>{_esc(x.get('ts'))}</td><td>{_badge(x.get('ok'))}</td>"
                f"<td>{_esc(x.get('retrieval', {}).get('metrics', {}).get('recall@5'))}</td>"
                f"<td>{_esc(x.get('retrieval', {}).get('metrics', {}).get('mrr@10'))}</td>"
                f"<td>{_esc(x.get('verdict', {}).get('confusion', {}).get('accuracy'))}</td>"
                f"<td>{_esc(x.get('verdict', {}).get('labelled'))}</td>"
                f"<td>{len(x.get('replay', {}).get('mismatches', []))}</td></tr>"
                for x in reports
            )
            + "</table>"
        )
    parts.append(
        "<h2>Recent runs</h2><table><tr><th>run</th><th>steps</th><th>model calls</th>"
        "<th>tokens</th><th>cost USD</th><th>fallbacks</th><th>errors</th><th>last step</th></tr>"
        + "".join(
            f"<tr><td>{_esc(x['run_id'])}</td><td>{x['steps']}</td><td>{x['llm_calls']}</td>"
            f"<td>{x['tokens']}</td><td>{x['cost_usd']}</td><td>{x['fallbacks']}</td>"
            f"<td>{x['errors']}</td><td>{_esc(x['last_ts'])}</td></tr>"
            for x in runs
        )
        + "</table>"
    )
    return "".join(parts)

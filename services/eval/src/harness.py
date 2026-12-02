"""M13 nightly evaluation harness (guide 7, brief M13). Runs in the cluster as the `eval` Job
(k8s/eval-job.yaml, started by scripts/check_eval.sh from Jenkins' nightly build) and checks:

  retrieval  labelled queries through M6 /search: recall@5, MRR@10, hit@1 against the baseline
  verdict    the human-labelled set through M11: confusion matrix, accuracy, macro-F1
  replay     recent recorded decisions re-run through M11: the verdict must be identical
  drift      KB freshness and source mix, run cost/error/fallback rates, verdict changes on the
             labelled set and retrieval scores, each compared with the previous report

The report is stored by M13 (POST /eval/reports) and shown on its /dashboard. Exit code 1 when a
gate fails, so the Jenkins stage goes red:
  - retrieval recall@5 or MRR@10 more than RETRIEVAL_TOLERANCE below the baseline
  - any replayed decision differs
  - verdict accuracy below MIN_ACCURACY once at least MIN_LABELLED cases are labelled

    python -m src.harness                 # in the Job (URLs from app-config)
    python -m src.harness --no-store      # locally, print only
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from . import cases as vc

DATA = Path(
    os.environ.get("EVAL_DATA_DIR") or Path(__file__).resolve().parents[3] / "eval"
)  # image: /app/data; repo checkout: <repo>/eval
KB_URL = os.environ.get("KB_URL", "http://kb:8000").rstrip("/")
VERDICT_URL = os.environ.get("VERDICT_URL", "http://verdict:8000").rstrip("/")
AGENTOPS_URL = os.environ.get("AGENTOPS_URL", "http://agentops:8000").rstrip("/")
RETRIEVAL_TOLERANCE = float(os.environ.get("EVAL_RETRIEVAL_TOLERANCE", "0.05"))
MIN_ACCURACY = float(os.environ.get("EVAL_MIN_ACCURACY", "0.7"))
MIN_LABELLED = int(os.environ.get("EVAL_MIN_LABELLED", "10"))
REPLAY_RUNS = int(os.environ.get("EVAL_REPLAY_RUNS", "20"))
COMPARED = ("verdict", "stability", "score", "confidence", "weakest_dimension")
T = httpx.Timeout(120.0, connect=5.0)


# ---------------------------------------------------------------- retrieval


def _score(ranked: list[str], relevant: set[str]) -> dict[str, float]:
    found = relevant & set(ranked[:5])
    rr = next((1.0 / (i + 1) for i, c in enumerate(ranked[:10]) if c in relevant), 0.0)
    return {
        "recall@5": len(found) / len(relevant),
        "mrr@10": rr,
        "hit@1": 1.0 if ranked and ranked[0] in relevant else 0.0,
    }


def retrieval(http: Any) -> dict[str, Any]:
    qs = [
        q
        for q in yaml.safe_load((DATA / "retrieval/queries.yaml").read_text("utf-8"))["queries"]
        if q.get("relevant")
    ]
    rows = []
    for q in qs:
        r = http.post(f"{KB_URL}/search", json={"query": q["query"], "top_k": 30}, timeout=T)
        r.raise_for_status()
        ranked = list(dict.fromkeys(i["card_id"] for i in r.json()["items"]))[:10]
        rows.append({"id": q["id"], **_score(ranked, set(q["relevant"]))})
    keys = ("recall@5", "mrr@10", "hit@1")
    metrics = {k: round(sum(r[k] for r in rows) / len(rows), 3) for k in keys} if rows else {}
    baseline = json.loads((DATA / "retrieval/baseline.json").read_text("utf-8"))
    regressed = [
        k
        for k in ("recall@5", "mrr@10")
        if metrics and metrics[k] < baseline.get(k, 0) - RETRIEVAL_TOLERANCE
    ]
    return {
        "queries": len(rows),
        "metrics": metrics,
        "baseline": {k: baseline.get(k) for k in keys},
        "per_query": rows,
        "regressed": regressed,
        "ok": bool(rows) and not regressed,
    }


# ---------------------------------------------------------------- verdict labelled set


def verdict_set(http: Any) -> dict[str, Any]:
    all_cases = vc.load(DATA / "verdict/labelled_set.yaml")
    run_cases = [c for c in all_cases if "request" in c]  # frozen by run_cases.py
    predicted: dict[str, str] = {}
    for c in run_cases:
        r = http.post(
            f"{VERDICT_URL}/verdict", json=vc.to_request(c).model_dump(mode="json"), timeout=T
        )
        r.raise_for_status()
        predicted[c["id"]] = r.json()["verdict"]
    lab = vc.labelled(all_cases)
    conf = vc.confusion([(c["label"], predicted[c["id"]]) for c in lab])
    gated = conf["n"] >= MIN_LABELLED
    ok = not gated or (conf["accuracy"] or 0) >= MIN_ACCURACY
    dist: dict[str, int] = {}
    for v in predicted.values():
        dist[v] = dist.get(v, 0) + 1
    return {
        "cases": len(all_cases),
        "run": len(run_cases),
        "labelled": conf["n"],
        "confusion": conf,
        "predicted": predicted,
        "distribution": dist,
        "gated": gated,
        "ok": ok,
        "note": None if gated else f"fewer than {MIN_LABELLED} labelled cases: not gated yet",
    }


# ---------------------------------------------------------------- replay


def replay(http: Any) -> dict[str, Any]:
    r = http.get(f"{AGENTOPS_URL}/runs", params={"limit": 200}, timeout=T)
    r.raise_for_status()
    checked, mismatches = 0, []
    for run in r.json():
        if checked >= REPLAY_RUNS:
            break
        t = http.get(f"{AGENTOPS_URL}/runs/{run['run_id']}/trace", timeout=T)
        if t.status_code != 200:
            continue
        decision = next(
            (
                x
                for x in reversed(t.json()["records"])
                if x["kind"] == "decision"
                and x["agent"] == "verdict_engine"
                and x.get("tool") == "verdict"
            ),
            None,
        )
        if decision is None:
            continue
        v = http.post(f"{VERDICT_URL}/verdict", json=json.loads(decision["input"]), timeout=T)
        if v.status_code != 200:
            mismatches.append({"run_id": run["run_id"], "error": f"verdict {v.status_code}"})
            checked += 1
            continue
        then, now = json.loads(decision["output"]), v.json()
        diffs = {k: [then.get(k), now.get(k)] for k in COMPARED if then.get(k) != now.get(k)}
        if diffs:
            mismatches.append({"run_id": run["run_id"], "differences": diffs})
        checked += 1
    return {"replayed": checked, "mismatches": mismatches, "ok": not mismatches}


# ---------------------------------------------------------------- drift


def drift(http: Any, report: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {"warnings": []}
    try:
        s = http.get(f"{KB_URL}/stats", timeout=T)
        out["kb"] = s.json() if s.status_code == 200 else None
    except httpx.HTTPError:
        out["kb"] = None
    for src in (out["kb"] or {}).get("per_source", []):
        fresh = src.get("pct_fetched_last_30d")
        if fresh is not None and float(fresh) < 20:
            out["warnings"].append(f"{src['source']}: only {fresh}% of cards are under 30 days old")
    try:
        runs = http.get(f"{AGENTOPS_URL}/runs", params={"limit": 50}, timeout=T).json()
    except (httpx.HTTPError, ValueError):
        runs = []
    if runs:
        n = len(runs)
        out["runs"] = {
            "n": n,
            "avg_cost_usd": round(sum(r["cost_usd"] for r in runs) / n, 6),
            "avg_llm_calls": round(sum(r["llm_calls"] for r in runs) / n, 2),
            "error_rate": round(sum(r["errors"] > 0 for r in runs) / n, 3),
            "fallback_rate": round(sum(r["fallbacks"] > 0 for r in runs) / n, 3),
        }
    if previous:
        before = previous.get("verdict", {}).get("predicted", {})
        now = report["verdict"]["predicted"]
        changed = sorted(k for k in now if k in before and before[k] != now[k])
        out["verdict_changes"] = {k: [before[k], now[k]] for k in changed}
        if changed:
            out["warnings"].append(f"{len(changed)} labelled-set verdicts changed since last run")
        pm = previous.get("retrieval", {}).get("metrics", {})
        cm = report["retrieval"]["metrics"]
        out["retrieval_delta"] = {k: round(cm[k] - pm[k], 3) for k in cm if k in pm}
        for k in ("error_rate", "fallback_rate"):
            p, c = previous.get("drift", {}).get("runs", {}).get(k), out.get("runs", {}).get(k)
            if p is not None and c is not None and c - p > 0.2:
                out["warnings"].append(f"{k} rose from {p} to {c}")
    return out


# ---------------------------------------------------------------- run


def run(http: Any = httpx, store: bool = True) -> dict[str, Any]:
    previous = None
    if store:
        try:
            r = http.get(f"{AGENTOPS_URL}/eval/reports", params={"limit": 1}, timeout=T)
            previous = (r.json() or [None])[0] if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            previous = None
    report: dict[str, Any] = {"ts": datetime.now(UTC).isoformat(timespec="seconds")}
    for name, fn in (("retrieval", retrieval), ("verdict", verdict_set), ("replay", replay)):
        try:
            report[name] = fn(http)
        except Exception as exc:  # one broken check must not hide the others
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if "predicted" in report["verdict"] and "metrics" in report["retrieval"]:
        report["drift"] = drift(http, report, previous)
    else:
        report["drift"] = {"warnings": ["drift skipped: a check failed to run"]}
    report["ok"] = all(report[k].get("ok") for k in ("retrieval", "verdict", "replay"))
    if store:
        try:
            http.post(f"{AGENTOPS_URL}/eval/reports", json=report, timeout=T)
        except httpx.HTTPError as exc:
            report.setdefault("drift", {}).setdefault("warnings", []).append(
                f"report not stored: {exc}"
            )
    return report


def summary(r: dict[str, Any]) -> str:
    lines = [f"evaluation {r['ts']}: {'PASS' if r['ok'] else 'FAIL'}"]
    ret = r["retrieval"]
    if "metrics" in ret:
        lines.append(
            f"retrieval  {ret['queries']} queries {ret['metrics']} baseline {ret['baseline']}"
            + (f" REGRESSED {ret['regressed']}" if ret["regressed"] else "")
        )
    else:
        lines.append(f"retrieval  ERROR {ret.get('error')}")
    v = r["verdict"]
    if "confusion" in v:
        lines.append(
            f"verdict    {v['cases']} cases, {v.get('run', 0)} run, {v['labelled']} labelled; "
            f"{v['distribution']}"
        )
        lines.append(vc.format_matrix(v["confusion"]))
        if v["note"]:
            lines.append(f"           {v['note']}")
    else:
        lines.append(f"verdict    ERROR {v.get('error')}")
    rp = r["replay"]
    lines.append(
        f"replay     {rp.get('replayed', 0)} decisions, {len(rp.get('mismatches', []))} differ"
        if "replayed" in rp
        else f"replay     ERROR {rp.get('error')}"
    )
    for w in r["drift"].get("warnings", []):
        lines.append(f"drift      WARNING {w}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="IdeaGen nightly evaluation")
    ap.add_argument("--no-store", action="store_true", help="print only; do not store the report")
    args = ap.parse_args(argv)
    report = run(store=not args.no_store)
    print(summary(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

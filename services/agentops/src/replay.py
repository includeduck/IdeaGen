"""Replay a stored run (guide 7): re-run the decision from its recorded inputs, with no model or
tool calls, and check the verdict is identical. Proves the verdict is reproducible from the
trace alone.

    python -m src.replay run_ab12cd34            # TRACES_DIR and VERDICT_URL from the env
    kubectl -n idea-validator exec deploy/agentops -- python -m src.replay run_ab12cd34
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import httpx
from idea_schemas import TraceKind, VerdictRequest

from .main import read_trace

VERDICT_URL = os.environ.get("VERDICT_URL", "http://verdict:8000").rstrip("/")
COMPARED = ("verdict", "stability", "score", "confidence", "weakest_dimension")


def replay(run_id: str, http: object = httpx) -> dict[str, object]:
    recs = read_trace(run_id)
    for r in recs:
        print(
            f"{r.ts:%H:%M:%S} {r.agent:24} {r.kind.value:9} {(r.tool or ''):12} "
            f"{r.latency_ms:6} ms  {r.tokens_in + r.tokens_out:5} tok  "
            f"{'FALLBACK ' if r.fallback else ''}{'ERROR ' + (r.error or '') if r.error else ''}"
        )
    decision = next(
        (
            r
            for r in reversed(recs)
            if r.kind is TraceKind.DECISION and r.agent == "verdict_engine" and r.tool == "verdict"
        ),
        None,
    )
    if decision is None:
        return {"run_id": run_id, "replayed": False, "reason": "no recorded verdict decision"}
    req = VerdictRequest.model_validate_json(decision.input)
    resp = http.post(f"{VERDICT_URL}/verdict", json=req.model_dump(mode="json"), timeout=30)  # type: ignore[attr-defined]
    resp.raise_for_status()
    then, now = json.loads(decision.output), resp.json()
    diffs = {k: (then.get(k), now.get(k)) for k in COMPARED if then.get(k) != now.get(k)}
    return {
        "run_id": run_id,
        "replayed": True,
        "identical": not diffs,
        "differences": diffs,
        "verdict": now.get("verdict"),
        "score": now.get("score"),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_id")
    args = ap.parse_args(argv)
    result = replay(args.run_id)
    print(json.dumps(result, indent=2))
    return 0 if result.get("identical") else 1


if __name__ == "__main__":
    sys.exit(main())

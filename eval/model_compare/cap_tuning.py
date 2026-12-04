"""In the validators pod (cwd /app): capture M9's ScoreRequests for the 30 tuning ideas.
Same idea text and profile as eval/verdict/run_cases.py sends to /assess."""

import json
import sys

import yaml

sys.path[:0] = ["/app", "/tmp"]
from capture import CaptureCtx  # noqa: E402  (copied to /tmp)
from cases import PROFILES  # noqa: E402  (copied to /tmp)
from src import assess  # noqa: E402

cases = yaml.safe_load(open("/tmp/labelled_set.yaml", encoding="utf-8"))["cases"]
with open("/tmp/tuning_requests.jsonl", "w", encoding="utf-8") as out:
    for c in cases:
        ctx = CaptureCtx(f"run_qcmp{c['id']}", c.get("source_card") or "card_none")
        idea = f"{c['title']}\n{c['text']}".strip()
        p = PROFILES[c["profile"]]
        _, d_ev = assess.demand(ctx, idea)
        _, m_ev, _ = assess.market(ctx, idea)
        assess.fit(ctx, idea, p, m_ev + d_ev)
        assess.risk(ctx, idea)
        for r in ctx.requests:
            out.write(json.dumps({"case_id": c["id"], "request": r.model_dump(mode="json")}) + "\n")
        print(c["id"], len(ctx.requests), flush=True)

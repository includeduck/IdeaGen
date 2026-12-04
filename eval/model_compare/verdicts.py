"""Turn each model's scores into M11 verdicts and compare with Wasay's labels, on ideas both
models have fully scored. Gate facts are rebuilt the way M9 does (sources/platforms from the
evidence the scores cite; hours from the feasibility estimate); blockers and duplicate come from
the frozen production run (eval/verdict/requests.jsonl)."""

import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
S = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "services" / "verdict"))
import yaml  # noqa: E402
from idea_schemas import (  # noqa: E402
    Dimension,
    DimensionScore,
    GateInputs,
    VerdictRequest,
    load_verdict_config,
)
from idea_schemas.api.internal import ScoreRequest  # noqa: E402
from src.engine import decide  # noqa: E402

cfg = load_verdict_config(str(REPO / "config/verdict.yaml"))
labels = {
    c["id"]: c["label"]
    for c in yaml.safe_load((REPO / "eval/verdict/labelled_set.yaml").read_text(encoding="utf-8"))[
        "cases"
    ]
}
frozen = {
    json.loads(x)["case_id"]: json.loads(x)["request"]
    for x in (REPO / "eval/verdict/requests.jsonl").read_text(encoding="utf-8").splitlines()
    if x.strip()
}
reqs: dict = {}
for x in (S / "tuning_requests.jsonl").read_text(encoding="utf-8").splitlines():
    row = json.loads(x)
    r = ScoreRequest.model_validate(row["request"])
    reqs[(row["case_id"], r.dimension.value)] = r


def load(model: str) -> dict:
    p = S / f"scores_{model}.jsonl"
    return {
        (d["case_id"], d["dimension"]): d
        for d in map(json.loads, p.read_text(encoding="utf-8").splitlines())
        if d
    }


def verdict_request(case: str, scored: dict) -> VerdictRequest:
    f = VerdictRequest.model_validate(frozen[case])
    scores, cited, ev = [], set(), {}
    hours = f.gate_inputs.estimated_build_hours
    for d in Dimension:
        req = reqs[(case, d.value)]
        for e in req.evidence:
            ev[e.evidence_id] = e
        if d is Dimension.FEASIBILITY:
            hours = req.features.get("estimated_build_hours", hours)
        s = scored[(case, d.value)]
        if s["valid"]:
            scores.append(
                DimensionScore(
                    dimension=d,
                    score=s["score"],
                    confidence=s["confidence"],
                    evidence_ids=s["evidence_ids"],
                    features=req.features,
                    rubric_version=req.rubric_version,
                    model=s.get("model") or "?",
                )
            )
            cited.update(s["evidence_ids"])
        else:
            scores.append(
                DimensionScore(
                    dimension=d,
                    score=None,
                    confidence=0.0,
                    evidence_ids=[],
                    features=req.features,
                    rubric_version=req.rubric_version,
                    model="none",
                    abstained=True,
                    abstain_reason="invalid",
                )
            )
    used = [ev[i] for i in cited if i in ev] or list(ev.values())
    gates = GateInputs(
        n_sources=len({e.card_id for e in used}),
        n_platforms=len({e.source for e in used}),
        estimated_build_hours=hours,
        risk_blockers=f.gate_inputs.risk_blockers,
        duplicate_of=f.gate_inputs.duplicate_of,
    )
    return f.model_copy(update={"scores": scores, "gate_inputs": gates})


def gate(src: int, plat: int):
    g = cfg.gates.model_copy(update={"min_sources": src, "min_platforms": plat})
    return cfg.model_copy(update={"gates": g})


models = {m: load(m) for m in ("qwen", "gemini")}
complete = sorted(
    c for c in labels if all((c, d.value) in models[m] for m in models for d in Dimension)
)
print(f"{len(complete)} ideas fully scored by both: {', '.join(complete)}")
print(f"Wasay's labels on them: {dict(Counter(labels[c] for c in complete))}")
for name, conf in (("gate 3/2 (current)", cfg), ("gate 1/1", gate(1, 1))):
    for m in models:
        out = {c: decide(verdict_request(c, models[m]), conf).verdict.value for c in complete}
        agree = sum(out[c] == labels[c] for c in complete)
        gon = sum(out[c] == "GO" and labels[c] == "NO-GO" for c in complete)
        print(
            f"{name:18} {m:6}: agree {agree}/{len(complete)}  GO-on-NO-GO {gon}  "
            f"engine {dict(Counter(out.values()))}"
        )

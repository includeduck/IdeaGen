"""One-line status of the Qwen vs Gemini comparison."""

import json
import statistics
from pathlib import Path

S = Path(__file__).resolve().parent
parts = []
data = {}
for m in ("qwen", "gemini"):
    p = S / f"scores_{m}.jsonl"
    rows = (
        [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        if p.exists()
        else []
    )
    data[m] = {(r["case_id"], r["dimension"]): r for r in rows}
    v = [r for r in rows if r["valid"]]
    sc = [r["score"] for r in v]
    full = sum(1 for c in {r["case_id"] for r in rows} if sum(r["case_id"] == c for r in rows) == 6)
    left = (180 - len(rows)) * (statistics.mean(r["seconds"] for r in rows) if rows else 0) / 60
    parts.append(
        f"{m} {len(rows)}/180 ({full} ideas) valid {len(v) / max(1, len(rows)):.0%} "
        f"mean {statistics.mean(sc) if sc else 0:.2f} zeros {sum(s == 0 for s in sc)} "
        f"~{left:.0f} min left"
    )
both = [
    k
    for k in data["qwen"]
    if k in data["gemini"] and data["qwen"][k]["valid"] and data["gemini"][k]["valid"]
]
if both:
    d = [data["qwen"][k]["score"] - data["gemini"][k]["score"] for k in both]
    parts.append(f"both-valid n={len(both)} qwen-gemini {statistics.mean(d):+.2f}")
print(" | ".join(parts), flush=True)

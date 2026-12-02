"""Retrieval evaluation for M6 (brief: retrieval quality measured on >= 20 queries).

    python eval/retrieval/run_eval.py                    # score every method, print a table
    python eval/retrieval/run_eval.py --pool 10 --out p  # write candidate pools for labelling
    python eval/retrieval/run_eval.py --save-baseline    # store hybrid+rerank as the baseline

Needs DATABASE_URL pointing at a KB loaded from data/snapshot (python -m src.ingest ...).
Methods: vector-only, keyword-only, hybrid (RRF), hybrid + cross-encoder rerank.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "kb"))

from idea_schemas.api.internal import SearchFilters, SearchRequest  # noqa: E402
from src import search  # noqa: E402
from src.db import session_factory  # noqa: E402

HERE = Path(__file__).resolve().parent
QUERIES = HERE / "queries.yaml"
BASELINE = HERE / "baseline.json"
RESULTS = ROOT / "eval" / "results"
K_RECALL = 5
K_MRR = 10


def cards_for(method: str, query: str, k: int = K_MRR) -> list[str]:
    """Ranked unique card ids for one query under one method."""
    f = SearchFilters()
    with session_factory()() as s:
        if method == "vector":
            hits = search.vector_hits(s, query, f, k * 3)
        elif method == "keyword":
            hits = search.keyword_hits(s, query, f, k * 3)
        elif method == "hybrid":
            hits = search.rrf(
                search.vector_hits(s, query, f, search.CANDIDATES),
                search.keyword_hits(s, query, f, search.CANDIDATES),
            )
        elif method == "hybrid+rerank":
            items = search.search(s, SearchRequest(query=query, top_k=k * 3), use_rerank=True)
            return list(dict.fromkeys(i.card_id for i in items))[:k]
        else:
            raise ValueError(method)
    return list(dict.fromkeys(h.card_id for h in hits))[:k]


def score(ranked: list[str], relevant: set[str]) -> dict[str, float]:
    if not relevant:
        return {"recall@5": 0.0, "mrr@10": 0.0, "hit@1": 0.0}
    found = relevant & set(ranked[:K_RECALL])
    rr = next((1.0 / (i + 1) for i, c in enumerate(ranked[:K_MRR]) if c in relevant), 0.0)
    return {
        "recall@5": len(found) / len(relevant),
        "mrr@10": rr,
        "hit@1": 1.0 if ranked and ranked[0] in relevant else 0.0,
    }


def evaluate(methods: list[str]) -> dict[str, dict[str, float]]:
    all_qs = yaml.safe_load(QUERIES.read_text(encoding="utf-8"))["queries"]
    qs = [q for q in all_qs if q["relevant"]]
    out: dict[str, dict[str, float]] = {}
    for m in methods:
        rows = [score(cards_for(m, q["query"]), set(q["relevant"])) for q in qs]
        out[m] = {k: round(sum(r[k] for r in rows) / len(rows), 3) for k in rows[0]}
        out[m]["queries"] = len(rows)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pool", type=int, help="write top-N candidate pools for labelling")
    ap.add_argument("--out", type=Path, default=HERE / "pools.json")
    ap.add_argument("--save-baseline", action="store_true")
    args = ap.parse_args()

    if args.pool:
        qs = yaml.safe_load(QUERIES.read_text(encoding="utf-8"))["queries"]
        pools = {
            q["id"]: sorted(
                {
                    c
                    for m in ("vector", "keyword", "hybrid", "hybrid+rerank")
                    for c in cards_for(m, q["query"], args.pool)
                }
            )
            for q in qs
        }
        args.out.write_text(json.dumps(pools, indent=2), encoding="utf-8")
        print(f"wrote pools for {len(pools)} queries to {args.out}")
        return 0

    methods = ["vector", "keyword", "hybrid", "hybrid+rerank"]
    res = evaluate(methods)
    print(f"{'method':16} recall@5  mrr@10  hit@1  (n={res[methods[0]]['queries']})")
    for m, r in res.items():
        print(f"{m:16} {r['recall@5']:8.3f} {r['mrr@10']:7.3f} {r['hit@1']:6.3f}")
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    (RESULTS / f"retrieval-{stamp}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    if args.save_baseline:
        BASELINE.write_text(json.dumps(res["hybrid+rerank"], indent=2) + "\n", encoding="utf-8")
        print(f"baseline saved: {BASELINE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

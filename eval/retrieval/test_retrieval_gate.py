"""Retrieval quality gate (guide 8.1): fails a PR if retrieval on the committed card snapshot
drops below the stored baseline. Loads data/snapshot/cards.jsonl.gz into a throw-away
database, then scores hybrid + rerank on eval/retrieval/queries.yaml.

    pytest eval/retrieval -q        (needs Postgres with pgvector; skips otherwise)
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from testsupport.throwaway_pg import throwaway_database  # noqa: E402

KB = ROOT / "services" / "kb"
SNAPSHOT = ROOT / "data" / "snapshot" / "cards.jsonl.gz"
BASELINE = Path(__file__).with_name("baseline.json")
TOLERANCE = 0.02


@pytest.fixture(scope="module")
def loaded_kb() -> Iterator[None]:
    if not SNAPSHOT.exists() or not BASELINE.exists():
        pytest.skip("no snapshot or baseline committed yet")
    with throwaway_database("gate") as url:
        os.environ["DATABASE_URL"] = url
        sys.path.insert(0, str(KB))
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(KB / "alembic.ini"))
        cfg.set_main_option("script_location", str(KB / "migrations"))
        command.upgrade(cfg, "head")
        from src import db, ingest

        db.engine.cache_clear()
        db.session_factory.cache_clear()
        try:
            ingest.run([SNAPSHOT])
            yield
        finally:
            db.engine().dispose()  # close pooled connections before the drop
            db.engine.cache_clear()
            db.session_factory.cache_clear()


def test_retrieval_does_not_regress(loaded_kb: None) -> None:
    sys.path.insert(0, str(Path(__file__).parent))
    import run_eval

    got = run_eval.evaluate(["hybrid+rerank"])["hybrid+rerank"]
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    for metric in ("recall@5", "mrr@10"):
        assert got[metric] >= base[metric] - TOLERANCE, (
            f"{metric} {got[metric]} < baseline {base[metric]} - {TOLERANCE}"
        )

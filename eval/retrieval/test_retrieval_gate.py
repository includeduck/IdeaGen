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
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / "services" / "kb"
SNAPSHOT = ROOT / "data" / "snapshot" / "cards.jsonl.gz"
BASELINE = Path(__file__).with_name("baseline.json")
TOLERANCE = 0.02
ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL", "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/postgres"
)
DB = "ideagen_retrieval_gate"


@pytest.fixture(scope="module")
def loaded_kb() -> Iterator[None]:
    if not SNAPSHOT.exists() or not BASELINE.exists():
        pytest.skip("no snapshot or baseline committed yet")
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))
            c.execute(sa.text(f"CREATE DATABASE {DB}"))
    except OperationalError:
        pytest.skip("Postgres not reachable")
    os.environ["DATABASE_URL"] = ADMIN_URL.rsplit("/", 1)[0] + f"/{DB}"
    sys.path.insert(0, str(KB))
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(KB / "alembic.ini"))
    cfg.set_main_option("script_location", str(KB / "migrations"))
    command.upgrade(cfg, "head")
    from src import db, ingest

    db.engine.cache_clear()
    db.session_factory.cache_clear()
    ingest.run([SNAPSHOT])
    yield
    db.engine().dispose()
    db.engine.cache_clear()
    with admin.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)"))


def test_retrieval_does_not_regress(loaded_kb: None) -> None:
    sys.path.insert(0, str(Path(__file__).parent))
    import run_eval

    got = run_eval.evaluate(["hybrid+rerank"])["hybrid+rerank"]
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    for metric in ("recall@5", "mrr@10"):
        assert got[metric] >= base[metric] - TOLERANCE, (
            f"{metric} {got[metric]} < baseline {base[metric]} - {TOLERANCE}"
        )

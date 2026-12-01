"""Migration tests against a real Postgres (docker compose --profile lite up -d).

They use a throw-away database ``ideagen_test`` and skip if Postgres is not reachable.
Set ``TEST_DATABASE_ADMIN_URL`` to point elsewhere (CI uses a Postgres service container).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError, OperationalError
from src.db.models import Base

SERVICE = Path(__file__).resolve().parents[1]
ADMIN_URL = os.environ.get(
    "TEST_DATABASE_ADMIN_URL",
    "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/postgres",
)
TEST_DB = "ideagen_test"
TEST_URL = ADMIN_URL.rsplit("/", 1)[0] + f"/{TEST_DB}"

TABLES = {
    "users",
    "profiles",
    "ideas",
    "idea_versions",
    "runs",
    "verdicts",
    "dimension_scores",
    "approvals",
    "traces_index",
    "conversations",
}


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
            c.execute(sa.text(f"CREATE DATABASE {TEST_DB}"))
    except OperationalError:
        pytest.skip("Postgres not reachable; run: docker compose --profile lite up -d")
    yield TEST_URL
    with admin.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
    admin.dispose()


def _alembic(url: str) -> Config:
    cfg = Config(str(SERVICE / "alembic.ini"))
    cfg.set_main_option("script_location", str(SERVICE / "migrations"))
    os.environ["DATABASE_URL"] = url
    return cfg


@pytest.fixture(scope="module")
def engine(db_url: str) -> Iterator[sa.Engine]:
    command.upgrade(_alembic(db_url), "head")
    eng = sa.create_engine(db_url)
    yield eng
    eng.dispose()


def test_upgrade_creates_all_tables(engine: sa.Engine) -> None:
    assert TABLES <= set(sa.inspect(engine).get_table_names())


def test_models_match_migrations(engine: sa.Engine) -> None:
    """If this fails, a model changed without a migration: run `alembic revision --autogenerate`."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def _seed(conn: sa.Connection) -> None:
    conn.execute(
        sa.text("INSERT INTO users (id, email, password_hash) VALUES ('u_1', 'a@b.c', 'x')")
    )
    conn.execute(
        sa.text(
            "INSERT INTO ideas (id, user_id, title, origin) VALUES ('idea_1', 'u_1', 't', 'own')"
        )
    )
    conn.execute(
        sa.text("INSERT INTO idea_versions (idea_id, version, text) VALUES ('idea_1', 1, 'x')")
    )
    conn.execute(
        sa.text(
            "INSERT INTO runs (id, user_id, kind, idea_id, version, budget_usd, profile_version,"
            " rubrics_version) VALUES ('run_1', 'u_1', 'validate', 'idea_1', 1, 0.15, 1, 'r1')"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO verdicts (idea_id, version, run_id, verdict, confidence, config_version,"
            " rubrics_version, payload) VALUES ('idea_1', 1, 'run_1', 'GO', 0.7,"
            " 'verdict_config@v1', 'r1', '{}')"
        )
    )


@pytest.mark.parametrize(
    "sql",
    [
        # a score must cite evidence or abstain
        "INSERT INTO dimension_scores (verdict_id, dimension, score, confidence, rubric_version,"
        " model) VALUES ((SELECT id FROM verdicts), 'risk', 3, 0.5, 'risk@v1', 'm')",
        # unknown dimension
        "INSERT INTO dimension_scores (verdict_id, dimension, score, confidence, evidence_ids,"
        " rubric_version, model) VALUES ((SELECT id FROM verdicts), 'vibes', 3, 0.5,"
        " '{card_1#c0}', 'r@v1', 'm')",
        # unknown verdict label
        "UPDATE verdicts SET verdict = 'MAYBE'",
        # bad goal
        "INSERT INTO profiles (user_id, hours_per_week, weeks_available, goal)"
        " VALUES ('u_1', 10, 12, 'fame')",
        # id prefix
        "INSERT INTO users (id, email, password_hash) VALUES ('user1', 'x@y.z', 'x')",
    ],
)
def test_constraints_reject_bad_rows(engine: sa.Engine, sql: str) -> None:
    with engine.connect() as conn:
        trans = conn.begin()
        _seed(conn)
        with pytest.raises(IntegrityError):
            conn.execute(sa.text(sql))
        trans.rollback()


def test_valid_score_and_abstention_accepted(engine: sa.Engine) -> None:
    with engine.connect() as conn:
        trans = conn.begin()
        _seed(conn)
        conn.execute(
            sa.text(
                "INSERT INTO dimension_scores (verdict_id, dimension, score, confidence,"
                " evidence_ids, rubric_version, model) VALUES ((SELECT id FROM verdicts),"
                " 'risk', 3.5, 0.75, '{card_8f21#c2}', 'risk@v1', 'scorer-lora@v1')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO dimension_scores (verdict_id, dimension, score, confidence,"
                " abstained, rubric_version, model) VALUES ((SELECT id FROM verdicts),"
                " 'competition', NULL, 0, true, 'competition@v1', 'scorer-lora@v1')"
            )
        )
        trans.rollback()


def test_downgrade_and_reupgrade(db_url: str, engine: sa.Engine) -> None:
    cfg = _alembic(db_url)
    command.downgrade(cfg, "base")
    assert not (TABLES & set(sa.inspect(sa.create_engine(db_url)).get_table_names()))
    command.upgrade(cfg, "head")
    assert TABLES <= set(sa.inspect(sa.create_engine(db_url)).get_table_names())

"""The guarantee behind every database test: a run never touches a database it did not
create, and always removes the one it did, even when the test body fails."""

from __future__ import annotations

import secrets

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

from testsupport.throwaway_pg import admin_url, throwaway_database


def _databases() -> set[str]:
    eng = sa.create_engine(admin_url())
    try:
        with eng.connect() as c:
            return {r[0] for r in c.execute(sa.text("SELECT datname FROM pg_database"))}
    finally:
        eng.dispose()


@pytest.fixture
def existing_db() -> str:
    """A database that exists before the test, standing in for a developer's own data."""
    name = f"ideagen_keepme_{secrets.token_hex(4)}"
    admin = sa.create_engine(admin_url(), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    except OperationalError:
        pytest.skip("Postgres not reachable")
    yield name
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}"'))
    admin.dispose()


def test_creates_a_fresh_db_and_leaves_others_alone(existing_db: str) -> None:
    with throwaway_database("selftest") as url:
        name = url.rsplit("/", 1)[1]
        assert name.startswith("ideagen_t_selftest_") and name != existing_db
        assert name in _databases()
    after = _databases()
    assert name not in after
    assert existing_db in after


def test_drops_its_db_even_when_the_test_fails(existing_db: str) -> None:
    with pytest.raises(RuntimeError), throwaway_database("selftest") as url:
        name = url.rsplit("/", 1)[1]
        raise RuntimeError("test body failed")
    assert name not in _databases()
    assert existing_db in _databases()


def test_rejects_unsafe_labels() -> None:
    with pytest.raises(ValueError), throwaway_database("Bad-Label; DROP"):
        pass

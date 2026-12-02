"""Throw-away Postgres databases for tests.

Every call creates a NEW database with a random name (``ideagen_t_<label>_<hex>``) and drops
only that database afterwards, in ``finally``. Nothing ever drops a database it did not just
create: if the name somehow exists, CREATE DATABASE fails and the test skips. So pointing
TEST_DATABASE_ADMIN_URL at a developer's Postgres can never delete their data.

    with throwaway_database("kb") as url:   # skips the test if Postgres is unreachable
        ...

In CI set TEST_DATABASE_REQUIRED=1: an unreachable Postgres then FAILS the test instead of
skipping it, so a broken database service can never look like a green run.
"""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError, ProgrammingError

DEFAULT_ADMIN_URL = "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/postgres"
_NAME = re.compile(r"^ideagen_t_[a-z0-9]+_[0-9a-f]{8}$")


def admin_url() -> str:
    return os.environ.get("TEST_DATABASE_ADMIN_URL", DEFAULT_ADMIN_URL)


@contextmanager
def throwaway_database(label: str) -> Iterator[str]:
    """Yield a SQLAlchemy URL to a fresh, empty database that is dropped afterwards."""
    name = f"ideagen_t_{label}_{secrets.token_hex(4)}"
    if not _NAME.match(name):  # label must be lowercase alphanumeric
        raise ValueError(f"bad label {label!r}")
    admin = sa.create_engine(admin_url(), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    except (OperationalError, ProgrammingError) as exc:
        admin.dispose()
        why = f"cannot create a throw-away test database: {type(exc).__name__}"
        if os.environ.get("TEST_DATABASE_REQUIRED") == "1":
            pytest.fail(why)
        pytest.skip(why)
    try:
        yield admin_url().rsplit("/", 1)[0] + f"/{name}"
    finally:
        with admin.connect() as c:
            c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()

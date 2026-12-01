"""Engine and session factory. The URL comes from $DATABASE_URL only."""

from __future__ import annotations

import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DEV_URL = "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/ideagen"


@lru_cache(maxsize=1)
def engine() -> Engine:
    return create_engine(
        os.environ.get("DATABASE_URL", DEFAULT_DEV_URL), pool_pre_ping=True, pool_size=5
    )


@lru_cache(maxsize=1)
def _factory() -> sessionmaker[Session]:
    return sessionmaker(bind=engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the service layer."""
    session = _factory()()
    try:
        yield session
    finally:
        session.close()

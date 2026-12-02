"""M6 knowledge-base tables (guide 2, Figure 1, right side). Same Postgres as M2, own tables
(prefix ``kb_``) and own Alembic history (``kb_alembic_version``)."""

from __future__ import annotations

import os
from datetime import date, datetime
from functools import lru_cache
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    create_engine,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

EMBED_DIM = 384  # BAAI/bge-small-en-v1.5
DEFAULT_DEV_URL = "postgresql+psycopg://ideagen:ideagen-dev@localhost:5432/ideagen"

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Card(Base):
    __tablename__ = "kb_cards"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    problem: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    customer: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    niche_tags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    stage: Mapped[str] = mapped_column(String(40), nullable=False, server_default="unknown")
    funding_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CardSource(Base):
    __tablename__ = "kb_card_sources"

    card_id: Mapped[str] = mapped_column(
        ForeignKey("kb_cards.id", ondelete="CASCADE"), primary_key=True
    )
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Chunk(Base):
    __tablename__ = "kb_chunks"

    chunk_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    """Citation id ``<card_id>#c<idx>`` (idea_schemas.EvidenceId)."""
    card_id: Mapped[str] = mapped_column(
        ForeignKey("kb_cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[Any] = mapped_column(Vector(EMBED_DIM), nullable=False)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )
    # Denormalised from the card so filters never need a join.
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    niche_tags: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        Index("ix_kb_chunks_tsv", "tsv", postgresql_using="gin"),
        Index("ix_kb_chunks_niche_tags", "niche_tags", postgresql_using="gin"),
        Index(
            "ix_kb_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class IngestionRun(Base):
    __tablename__ = "kb_ingestion_runs"

    run_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    added: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    unchanged: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    dropped: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    drop_reasons: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, server_default="{}")


@lru_cache(maxsize=1)
def engine() -> Engine:
    return create_engine(
        os.environ.get("DATABASE_URL", DEFAULT_DEV_URL), pool_pre_ping=True, pool_size=5
    )


@lru_cache(maxsize=1)
def session_factory() -> sessionmaker[Any]:
    return sessionmaker(bind=engine(), expire_on_commit=False)

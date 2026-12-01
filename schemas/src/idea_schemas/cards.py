"""Idea cards: the unit of knowledge in M6 (guide §2.1)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import Field, HttpUrl

from .common import CardId, Contract, NonNegFloat, Source, Timestamp


class IdeaCard(Contract):
    """One product / startup / idea collected by a scout and stored in M6."""

    id: CardId
    name: Annotated[str, Field(min_length=1, max_length=200)]
    summary: Annotated[str, Field(max_length=500, description="One line on what it does")]
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = Field(default_factory=list)
    stage: Annotated[str, Field(description="launched | seed | series_a | ... | unknown")] = (
        "unknown"
    )
    funding_usd: NonNegFloat | None = None
    source: Source
    url: HttpUrl
    published_at: date | None = None
    fetched_at: Timestamp
    text: Annotated[str, Field(description="Cleaned, sanitised text used for embeddings")]


class CardSource(Contract):
    """Every platform/url a (deduplicated) card was seen on."""

    card_id: CardId
    platform: Source
    url: HttpUrl
    fetched_at: Timestamp

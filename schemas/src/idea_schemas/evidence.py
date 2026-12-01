"""Evidence items returned by M6 search (guide §2.2)."""

from __future__ import annotations

from pydantic import HttpUrl

from .common import CardId, Contract, EvidenceId, Source, Timestamp


class EvidenceItem(Contract):
    evidence_id: EvidenceId
    card_id: CardId
    quote: str
    source: Source
    url: HttpUrl
    retrieved_at: Timestamp
    relevance: float | None = None
    """Reranker score, present on search results only."""

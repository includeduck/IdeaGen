"""Internal service endpoints (guide 3): M5, M6, M10, M12, M13 and the health probes.

M11 (``/verdict``, ``/whatif``) request types live in :mod:`idea_schemas.verdict`.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field, HttpUrl

from ..common import (
    Contract,
    Dimension,
    EvidenceId,
    NonNegFloat,
    RunId,
    Source,
    Timestamp,
    VersionTag,
)
from ..evidence import EvidenceItem
from ..trace import TraceRecord

# ---------------------------------------------------------------- every service


class Health(Contract):
    """``GET /health``: the process is alive."""

    status: str = "ok"
    service: str
    version: str


class Ready(Contract):
    """``GET /ready``: the service can serve now (e.g. its database is reachable)."""

    ready: bool
    checks: dict[str, bool] = Field(default_factory=dict)


class ErrorBody(Contract):
    """Body of every non-2xx response, in every service."""

    error: str
    """Machine-readable code, e.g. ``validation_error``, ``blocked_domain``, ``over_budget``."""
    detail: str = ""


# ---------------------------------------------------------------- M5 Tool Layer


class FetchRequest(Contract):
    """``POST /fetch`` on M5: the only way any pod reaches the internet."""

    url: HttpUrl
    source: Source
    run_id: RunId | None = None
    max_bytes: Annotated[int, Field(gt=0, le=5_000_000)] = 1_000_000
    use_cache: bool = True


class FetchBlockReason(StrEnum):
    DOMAIN_NOT_ALLOWED = "domain_not_allowed"
    ROBOTS_DISALLOWED = "robots_disallowed"
    RATE_LIMITED = "rate_limited"
    TOO_LARGE = "too_large"
    UPSTREAM_ERROR = "upstream_error"
    TIMEOUT = "timeout"


class FetchResponse(Contract):
    url: HttpUrl
    ok: bool
    status_code: int | None = None
    content_type: str | None = None
    text: str = ""
    """Sanitised body. Text aimed at models has been stripped; it is data, never instructions."""
    from_cache: bool = False
    removed_instructions: Annotated[int, Field(ge=0)] = 0
    """How many model-directed instruction spans the sanitiser removed."""
    blocked: FetchBlockReason | None = None
    retry_after_s: NonNegFloat | None = None
    fetched_at: Timestamp


class LLMMessage(Contract):
    role: Annotated[str, Field(pattern=r"^(system|user|assistant)$")]
    content: str


class LLMRequest(Contract):
    """``POST /llm/chat`` on M5: the only way any pod reaches the hosted model (only M5 has
    internet egress and holds the API key). M5 tries the configured models in order."""

    messages: Annotated[list[LLMMessage], Field(min_length=1)]
    max_tokens: Annotated[int, Field(ge=1, le=8000)] = 2000
    temperature: Annotated[float, Field(ge=0, le=2)] = 0.0
    json_mode: bool = True
    """Ask for a JSON object (models that ignore it are still validated by the caller)."""
    run_id: RunId | None = None
    exclude_models: list[str] = Field(default_factory=list)
    """Skip these models of the chain, e.g. one whose reply the caller just rejected as invalid
    (additive, schemas@v1-compatible). If every model is excluded, M5 answers ok=false."""


class LLMAttempt(Contract):
    model: str
    status: str
    """``ok``, ``rate_limited``, ``empty``, ``http_<code>``, ``timeout`` or ``error``."""
    latency_ms: Annotated[int, Field(ge=0)]


class LLMResponse(Contract):
    ok: bool
    model: str | None = None
    content: str = ""
    tokens_in: Annotated[int, Field(ge=0)] = 0
    tokens_out: Annotated[int, Field(ge=0)] = 0
    cost_usd: NonNegFloat = 0.0
    attempts: list[LLMAttempt] = Field(default_factory=list)


# ---------------------------------------------------------------- M6 Knowledge Base


class SearchFilters(Contract):
    sources: list[Source] = Field(default_factory=list)
    niches: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None


class SearchRequest(Contract):
    """``POST /search`` on M6 (hybrid search + rerank)."""

    query: Annotated[str, Field(min_length=1, max_length=2000)]
    top_k: Annotated[int, Field(ge=1, le=100)] = 10
    filters: SearchFilters = Field(default_factory=SearchFilters)
    run_id: RunId | None = None


class SearchResponse(Contract):
    items: list[EvidenceItem]
    cache_hit: bool = False


# ---------------------------------------------------------------- M10 Scoring Model


class ScoreRequest(Contract):
    """``POST /score`` on M10. Response is a :class:`idea_schemas.scores.DimensionScore`."""

    dimension: Dimension
    rubric_version: VersionTag
    idea: Annotated[str, Field(min_length=1)]
    evidence: list[EvidenceItem]
    features: dict[str, float] = Field(default_factory=dict)
    run_id: RunId | None = None


# ---------------------------------------------------------------- M12 Critic and Guardrails


class Claim(Contract):
    claim_id: str
    text: str
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    dimension: Dimension | None = None


class CheckRequest(Contract):
    """``POST /check`` on M12: is each claim supported by the evidence it cites?"""

    claims: Annotated[list[Claim], Field(min_length=1)]
    evidence: list[EvidenceItem]
    run_id: RunId | None = None


class ClaimVerdict(Contract):
    claim_id: str
    supported: bool
    reason: str
    unknown_evidence_ids: list[EvidenceId] = Field(default_factory=list)
    """Cited ids that are not in the supplied evidence (an automatic fail)."""


class CheckResponse(Contract):
    results: list[ClaimVerdict]


class InputRailRequest(Contract):
    """``POST /rail/input`` on M12: screen user text before any agent sees it."""

    text: str
    run_id: RunId | None = None


class InputRailResponse(Contract):
    allowed: bool
    reason: str = ""
    cleaned_text: str = ""


class BudgetCheckRequest(Contract):
    """``POST /budget/check`` on M12: does the next step need the user's approval (U4)?"""

    run_id: RunId
    spent_usd: NonNegFloat
    next_step_estimate_usd: NonNegFloat
    budget_usd: NonNegFloat
    action: str


class BudgetCheckResponse(Contract):
    needs_approval: bool
    projected_usd: NonNegFloat
    message: str = ""


# ---------------------------------------------------------------- M13 AgenticOps


class RunTrace(Contract):
    """``GET /runs/{id}/trace`` on M13. ``POST /trace`` takes one :class:`TraceRecord`."""

    run_id: RunId
    records: list[TraceRecord]
    total_cost_usd: NonNegFloat
    total_latency_ms: Annotated[int, Field(ge=0)]

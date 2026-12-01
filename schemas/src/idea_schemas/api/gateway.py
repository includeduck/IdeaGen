"""Public API of M1 (guide 3). The UI only ever talks to these endpoints.

| Method + path                         | Request                | Response                |
|---------------------------------------|------------------------|-------------------------|
| POST /auth/register                   | RegisterRequest        | TokenResponse           |
| POST /auth/login                      | LoginRequest           | TokenResponse           |
| GET  /profile                         | -                      | StudentProfile          |
| PUT  /profile                         | ProfileUpdate          | StudentProfile          |
| POST /discover                        | DiscoverRequest        | RunCreated              |
| POST /validate                        | ValidateRequest        | RunCreated              |
| GET  /runs/{id}                       | -                      | Run                     |
| GET  /runs/{id}/events  (SSE)         | -                      | stream of RunEvent      |
| POST /runs/{id}/answer                | AnswerRequest          | Run                     |
| POST /runs/{id}/approve               | ApproveRequest         | Run                     |
| POST /ideas/{id}/challenge            | ChallengeRequest       | ChallengeResponse       |
| POST /ideas/{id}/whatif               | WhatIfApplyRequest     | RunCreated              |
| GET  /ideas                           | -                      | list[IdeaSummary]       |
| GET  /ideas/{id}/versions             | -                      | list[IdeaVersionOut]    |
| GET  /compare?a=idea_1:2&b=idea_7:1   | -                      | CompareResponse         |
| GET  /metrics                         | -                      | Prometheus text         |

Errors use :class:`idea_schemas.api.internal.ErrorBody`. 401 when the token is missing,
422 on validation errors, 429 when rate limited.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import EmailStr, Field

from ..common import (
    Compute,
    Confidence,
    Contract,
    Dimension,
    EvidenceId,
    Goal,
    IdeaId,
    IdeaOrigin,
    NonNegFloat,
    RunId,
    Score0to5,
    Timestamp,
    UserId,
    VerdictLabel,
)
from ..verdict import Verdict

# ---------------------------------------------------------------- auth (U1)


class RegisterRequest(Contract):
    email: EmailStr
    password: Annotated[str, Field(min_length=8, max_length=128)]


class LoginRequest(Contract):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class TokenResponse(Contract):
    access_token: str
    token_type: str = "bearer"
    expires_in: Annotated[int, Field(gt=0)]
    user_id: UserId


# ---------------------------------------------------------------- profile (U1)


class ProfileUpdate(Contract):
    """Body of ``PUT /profile``. The server sets ``user_id`` and bumps ``profile_version``."""

    skills: list[str] = Field(default_factory=list)
    hours_per_week: Annotated[float, Field(gt=0, le=168)]
    weeks_available: Annotated[int, Field(gt=0, le=104)]
    team_size: Annotated[int, Field(ge=1, le=10)] = 1
    compute: Compute = Compute.LAPTOP
    goal: Goal
    interests: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- starting runs (U2, U5)


class DiscoverRequest(Contract):
    niche: str | None = None
    """``None`` means "in general"."""
    count: Annotated[int, Field(ge=1, le=10)] = 5


class ValidateRequest(Contract):
    title: Annotated[str, Field(min_length=3, max_length=200)]
    description: Annotated[str, Field(min_length=10, max_length=5000)]
    idea_id: IdeaId | None = None
    """Set to validate a new version of an existing idea (e.g. one Discover proposed)."""


class RunKind(StrEnum):
    DISCOVER = "discover"
    VALIDATE = "validate"
    WHATIF = "whatif"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_ANSWER = "waiting_for_answer"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    DONE = "done"
    FAILED = "failed"
    STOPPED_BUDGET = "stopped_budget"
    """The user declined an expensive step; partial results may exist."""


class RunCreated(Contract):
    run_id: RunId
    status: RunStatus = RunStatus.QUEUED


# ---------------------------------------------------------------- run state (U3-U5)


class ClarifyingQuestion(Contract):
    question_id: str
    text: str
    affects: list[Dimension]
    """Only questions that can change the result are asked (U5)."""
    options: list[str] | None = None


class ApprovalPrompt(Contract):
    approval_id: str
    action: str
    """e.g. "deep search: 40 more pages from GitHub and Hacker News"."""
    estimated_cost_usd: NonNegFloat
    spent_usd: NonNegFloat
    budget_usd: NonNegFloat
    message: str


class DiscoveredIdea(Contract):
    rank: Annotated[int, Field(ge=1)]
    idea_id: IdeaId
    title: str
    one_liner: str
    niche: str
    gap_evidence_ids: Annotated[list[EvidenceId], Field(min_length=1)]
    """Every generated idea cites the gap it fills (M8)."""
    reason: str
    verdict: Verdict


class DiscoverResult(Contract):
    ideas: list[DiscoveredIdea]
    dropped: list[str] = Field(default_factory=list)
    """Ideas the Skeptic defeated with evidence, with the reason, for transparency."""


class Run(Contract):
    run_id: RunId
    kind: RunKind
    status: RunStatus
    idea_id: IdeaId | None = None
    version: int | None = None
    created_at: Timestamp
    updated_at: Timestamp
    spent_usd: NonNegFloat = 0.0
    budget_usd: NonNegFloat
    pending_question: ClarifyingQuestion | None = None
    pending_approval: ApprovalPrompt | None = None
    verdict: Verdict | None = None
    """Set when a validate / whatif run is done."""
    discover: DiscoverResult | None = None
    """Set when a discover run is done."""
    error: str | None = None


class AnswerRequest(Contract):
    question_id: str
    answer: Annotated[str, Field(min_length=1, max_length=2000)]


class ApproveRequest(Contract):
    approval_id: str
    approve: bool


# ---------------------------------------------------------------- live events (U3)


class EventType(StrEnum):
    RUN_STARTED = "run_started"
    AGENT_STARTED = "agent_started"
    AGENT_FINISHED = "agent_finished"
    TOOL_CALL = "tool_call"
    LLM_CALL = "llm_call"
    DECISION = "decision"
    CACHE_HIT = "cache_hit"
    QUESTION = "question"
    APPROVAL_REQUIRED = "approval_required"
    IDEA_PROPOSED = "idea_proposed"
    IDEA_DROPPED = "idea_dropped"
    VERDICT = "verdict"
    ERROR = "error"
    RUN_FINISHED = "run_finished"


class RunEvent(Contract):
    """One Server-Sent Event on ``GET /runs/{id}/events``.

    Wire format: ``id: <seq>``, ``event: <type>``, ``data: <this object as JSON>``.
    The client reconnects with ``Last-Event-ID`` and the server replays from ``seq + 1``.
    The stream ends after ``run_finished``.
    """

    run_id: RunId
    seq: Annotated[int, Field(ge=0)]
    type: EventType
    ts: Timestamp
    agent: str | None = None
    tool: str | None = None
    message: str = ""
    step_cost_usd: NonNegFloat = 0.0
    spent_usd: NonNegFloat = 0.0
    """Cumulative spend of the run after this event."""
    budget_usd: NonNegFloat | None = None
    question: ClarifyingQuestion | None = None
    approval: ApprovalPrompt | None = None
    idea: DiscoveredIdea | None = None
    verdict: Verdict | None = None
    status: RunStatus | None = None


# ---------------------------------------------------------------- challenge, what-if (U7, U8)


class ChallengeRequest(Contract):
    version: Annotated[int, Field(ge=1)]
    dimension: Dimension
    claim: str
    """The claim text as shown on the card (a score's ``reason``)."""


class ChallengeOutcome(StrEnum):
    DEFENDED = "defended"
    REMOVED = "removed"


class ChallengeResponse(Contract):
    outcome: ChallengeOutcome
    reason: str
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    verdict: Verdict
    """The verdict after the challenge. When ``removed``, this is a new version."""


class WhatIfApplyRequest(Contract):
    """Apply one "what would make this GO" suggestion (by index) or a custom change.
    This re-runs the scorers and the engine and creates a new version."""

    version: Annotated[int, Field(ge=1)]
    suggestion_index: Annotated[int, Field(ge=0)] | None = None
    custom_change: Annotated[str, Field(min_length=3, max_length=2000)] | None = None


# ---------------------------------------------------------------- history, compare (U9)


class IdeaSummary(Contract):
    idea_id: IdeaId
    title: str
    origin: IdeaOrigin
    latest_version: Annotated[int, Field(ge=1)]
    latest_verdict: VerdictLabel | None = None
    latest_score: float | None = None
    updated_at: Timestamp


class IdeaVersionOut(Contract):
    idea_id: IdeaId
    version: Annotated[int, Field(ge=1)]
    text: str
    change_note: str = ""
    """What changed from the previous version, e.g. the applied what-if."""
    created_at: Timestamp
    verdict: Verdict | None = None


class CompareRow(Contract):
    dimension: Dimension
    a_score: Score0to5 | None
    b_score: Score0to5 | None
    a_confidence: Confidence
    b_confidence: Confidence


class CompareSide(Contract):
    idea_id: IdeaId
    version: Annotated[int, Field(ge=1)]
    title: str
    verdict: VerdictLabel
    score: float | None


class CompareResponse(Contract):
    a: CompareSide
    b: CompareSide
    rows: Annotated[list[CompareRow], Field(min_length=6, max_length=6)]

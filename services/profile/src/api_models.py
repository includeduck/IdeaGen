"""Internal M2 API bodies (called only by M1 gateway and M3 orchestrator).

Public shapes reuse ``idea_schemas``; these are the extra internal ones.
"""

from __future__ import annotations

from typing import Annotated, Any

from idea_schemas import Contract, IdeaOrigin, Verdict
from idea_schemas.api.gateway import (
    ApprovalPrompt,
    ClarifyingQuestion,
    DiscoverResult,
    RunKind,
    RunStatus,
)
from pydantic import EmailStr, Field


class UserCreate(Contract):
    email: EmailStr
    password_hash: Annotated[str, Field(min_length=20)]
    """Hashed by the gateway (argon2). M2 never sees a plain password."""


class EmailLookup(Contract):
    email: EmailStr


class UserOut(Contract):
    id: str
    email: EmailStr


class UserWithHash(UserOut):
    password_hash: str


class IdeaCreate(Contract):
    user_id: str
    title: Annotated[str, Field(min_length=3, max_length=200)]
    origin: IdeaOrigin
    text: Annotated[str, Field(min_length=1)]


class VersionCreate(Contract):
    text: Annotated[str, Field(min_length=1)]
    change_note: str = ""


class IdeaRef(Contract):
    idea_id: str
    version: int


class RunCreate(Contract):
    user_id: str
    kind: RunKind
    idea_id: str | None = None
    version: int | None = None
    budget_usd: Annotated[float, Field(ge=0)]
    profile_version: Annotated[int, Field(ge=1)]
    rubrics_version: str
    request: dict[str, Any] = Field(default_factory=dict)


class RunPatch(Contract):
    status: RunStatus | None = None
    spent_usd: Annotated[float, Field(ge=0)] | None = None
    question: ClarifyingQuestion | None = None
    approval: ApprovalPrompt | None = None
    clear_pending: bool = False
    verdict: Verdict | None = None
    discover: DiscoverResult | None = None
    error: str | None = None


class CacheKey(Contract):
    """Everything a cached verdict depends on (guide 12: profile and rubric versions in the key)."""

    idea_id: str
    version: int
    profile_version: int
    rubrics_version: str
    config_version: str


class CacheLookup(Contract):
    hit: bool
    verdict: Verdict | None = None

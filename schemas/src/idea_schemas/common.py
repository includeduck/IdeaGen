"""Shared base model, enums and id types used by every contract."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

SCHEMA_VERSION = "1.0.0"


class Contract(BaseModel):
    """Base for every message that crosses a module boundary.

    Unknown fields are rejected so a typo fails loudly instead of being dropped.
    Adding a field is a schema change: open a PR that both members approve.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, use_enum_values=False)


# ---------------------------------------------------------------- ids

CardId = Annotated[str, StringConstraints(pattern=r"^card_[A-Za-z0-9]+$")]
"""Knowledge-base card id, e.g. ``card_8f21``."""

EvidenceId = Annotated[str, StringConstraints(pattern=r"^card_[A-Za-z0-9]+#c\d+$")]
"""Chunk-level citation id, ``<card_id>#c<chunk index>``, e.g. ``card_8f21#c2``."""

RunId = Annotated[str, StringConstraints(pattern=r"^run_[A-Za-z0-9]+$")]
IdeaId = Annotated[str, StringConstraints(pattern=r"^idea_[A-Za-z0-9]+$")]
UserId = Annotated[str, StringConstraints(pattern=r"^u_[A-Za-z0-9]+$")]
VersionTag = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+@v\d+$")]
"""Versioned artefact name, e.g. ``demand_pain@v3`` or ``scorer-lora@v2``."""

Score0to5 = Annotated[float, Field(ge=0.0, le=5.0)]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
NonNegFloat = Annotated[float, Field(ge=0.0)]
Timestamp = datetime


# ---------------------------------------------------------------- enums


class Source(StrEnum):
    """Public platforms the scouts collect from (M4). At least 3 must be used."""

    HACKERNEWS = "hackernews"
    GITHUB = "github"
    YC = "yc"
    PRODUCTHUNT = "producthunt"
    REDDIT = "reddit"


class Dimension(StrEnum):
    """The six scored dimensions (brief §5.1). Higher is always better for the student."""

    DEMAND_PAIN = "demand_pain"
    COMPETITION = "competition"
    DIFFERENTIATION = "differentiation"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    LEARNING = "learning"


FLOOR_DIMENSIONS: tuple[Dimension, ...] = (
    Dimension.DEMAND_PAIN,
    Dimension.COMPETITION,
    Dimension.DIFFERENTIATION,
    Dimension.FEASIBILITY,
    Dimension.RISK,
)
"""The floor applies to the first five dimensions only (brief §5.3)."""


class Goal(StrEnum):
    STARTUP = "startup"
    PORTFOLIO = "portfolio"
    COURSE_PROJECT = "course_project"


class Compute(StrEnum):
    LAPTOP = "laptop"
    FREE_GPU = "free_gpu"
    PAID = "paid"


class VerdictLabel(StrEnum):
    GO = "GO"
    PIVOT = "PIVOT"
    NO_GO = "NO-GO"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Stability(StrEnum):
    STABLE = "STABLE"
    BORDERLINE = "BORDERLINE"


class Gate(StrEnum):
    """Hard gates, checked in this order (brief §5.2)."""

    EVIDENCE = "evidence"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    DUPLICATE = "duplicate"


class GateStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"


class IdeaOrigin(StrEnum):
    OWN = "own"
    GENERATED = "generated"

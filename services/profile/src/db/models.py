"""M2 application data (guide 2, Figure 1). Repositories in ``src/repositories`` use these;
routes never touch them directly.

Ids are text with a type prefix (``u_``, ``idea_``, ``run_``, ``ap_``) so they match the
contracts in ``idea_schemas``. Enumerations are text columns with CHECK constraints, so a
new value is a small migration rather than a Postgres ENUM change.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def _in(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


GOALS = ("startup", "portfolio", "course_project")
COMPUTE = ("laptop", "free_gpu", "paid")
ORIGINS = ("own", "generated")
RUN_KINDS = ("discover", "validate", "whatif")
RUN_STATUSES = (
    "queued",
    "running",
    "waiting_for_answer",
    "waiting_for_approval",
    "done",
    "failed",
    "stopped_budget",
)
VERDICTS = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")
STABILITY = ("STABLE", "BORDERLINE")
DIMENSIONS = (
    "demand_pain",
    "competition",
    "differentiation",
    "feasibility",
    "risk",
    "learning",
)
DECISIONS = ("pending", "approved", "declined")
ROLES = ("user", "assistant", "system")


def _now() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _now()

    profile: Mapped[Profile | None] = relationship(back_populates="user", uselist=False)

    __table_args__ = (CheckConstraint("id LIKE 'u\\_%'", name="id_prefix"),)


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    skills: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    hours_per_week: Mapped[float] = mapped_column(Float, nullable=False)
    weeks_available: Mapped[int] = mapped_column(Integer, nullable=False)
    team_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    compute: Mapped[str] = mapped_column(String(20), nullable=False, server_default="laptop")
    goal: Mapped[str] = mapped_column(String(20), nullable=False)
    interests: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default="{}")
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    """Bumped on every edit; part of every cache key."""
    updated_at: Mapped[datetime] = _now()

    user: Mapped[User] = relationship(back_populates="profile")

    __table_args__ = (
        CheckConstraint("hours_per_week > 0 AND hours_per_week <= 168", name="hours_range"),
        CheckConstraint("weeks_available > 0 AND weeks_available <= 104", name="weeks_range"),
        CheckConstraint("team_size BETWEEN 1 AND 10", name="team_range"),
        CheckConstraint(_in("compute", COMPUTE), name="compute_valid"),
        CheckConstraint(_in("goal", GOALS), name="goal_valid"),
        CheckConstraint("profile_version >= 1", name="version_positive"),
    )


class Idea(Base):
    __tablename__ = "ideas"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()

    versions: Mapped[list[IdeaVersion]] = relationship(
        back_populates="idea", order_by="IdeaVersion.version"
    )

    __table_args__ = (
        CheckConstraint("id LIKE 'idea\\_%'", name="id_prefix"),
        CheckConstraint(_in("origin", ORIGINS), name="origin_valid"),
    )


class IdeaVersion(Base):
    __tablename__ = "idea_versions"

    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    change_note: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    created_at: Mapped[datetime] = _now()

    idea: Mapped[Idea] = relationship(back_populates="versions")

    __table_args__ = (CheckConstraint("version >= 1", name="version_positive"),)


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="queued")
    idea_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    budget_usd: Mapped[float] = mapped_column(Float, nullable=False)
    spent_usd: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    rubrics_version: Mapped[str] = mapped_column(String(40), nullable=False)
    request: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    pending: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    """The open ClarifyingQuestion or ApprovalPrompt, if the run is waiting."""
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()

    __table_args__ = (
        CheckConstraint("id LIKE 'run\\_%'", name="id_prefix"),
        CheckConstraint(_in("kind", RUN_KINDS), name="kind_valid"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status_valid"),
        CheckConstraint("budget_usd >= 0 AND spent_usd >= 0", name="money_nonneg"),
        ForeignKeyConstraint(
            ["idea_id", "version"],
            ["idea_versions.idea_id", "idea_versions.version"],
            ondelete="SET NULL",
        ),
    )


class VerdictRow(Base):
    __tablename__ = "verdicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    verdict: Mapped[str] = mapped_column(String(30), nullable=False)
    stability: Mapped[str | None] = mapped_column(String(20), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    config_version: Mapped[str] = mapped_column(String(60), nullable=False)
    rubrics_version: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    """The full ``idea_schemas.Verdict`` as returned by M11."""
    created_at: Mapped[datetime] = _now()

    scores: Mapped[list[DimensionScoreRow]] = relationship(back_populates="verdict_row")

    __table_args__ = (
        ForeignKeyConstraint(
            ["idea_id", "version"],
            ["idea_versions.idea_id", "idea_versions.version"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("idea_id", "version", "run_id", name="uq_verdicts_idea_version_run"),
        CheckConstraint(_in("verdict", VERDICTS), name="verdict_valid"),
        CheckConstraint(
            "stability IS NULL OR " + _in("stability", STABILITY),
            name="stability_valid",
        ),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        Index("ix_verdicts_idea_version", "idea_id", "version"),
    )


class DimensionScoreRow(Base):
    __tablename__ = "dimension_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    verdict_id: Mapped[int] = mapped_column(
        ForeignKey("verdicts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dimension: Mapped[str] = mapped_column(String(30), nullable=False)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_ids: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default="{}"
    )
    rubric_version: Mapped[str] = mapped_column(String(60), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    reason: Mapped[str] = mapped_column(Text, nullable=False, server_default="")

    verdict_row: Mapped[VerdictRow] = relationship(back_populates="scores")

    __table_args__ = (
        UniqueConstraint("verdict_id", "dimension", name="uq_dimension_scores_verdict_dim"),
        CheckConstraint(_in("dimension", DIMENSIONS), name="dimension_valid"),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 5)", name="score_range"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        CheckConstraint(
            "(abstained AND score IS NULL) OR (NOT abstained AND score IS NOT NULL "
            "AND cardinality(evidence_ids) > 0)",
            name="evidence_or_abstain",
        ),
    )


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False)
    decision: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    created_at: Mapped[datetime] = _now()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("id LIKE 'ap\\_%'", name="id_prefix"),
        CheckConstraint(_in("decision", DECISIONS), name="decision_valid"),
    )


class TraceIndex(Base):
    """One row per run summarising its trace; the records themselves live in M13."""

    __tablename__ = "traces_index"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    n_steps: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    trace_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = _now()


class ConversationTurn(Base):
    """Clarifying questions and answers for an idea, one row per turn."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _now()

    __table_args__ = (
        CheckConstraint(_in("role", ROLES), name="role_valid"),
        Index("ix_conversations_idea_created", "idea_id", "created_at"),
    )

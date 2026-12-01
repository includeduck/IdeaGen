"""Service layer: business rules and conversion between rows and ``idea_schemas`` contracts.
Routes call these; these call repositories. Each public function commits its own unit of work."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime

from idea_schemas import StudentProfile, Verdict
from idea_schemas.api.gateway import (
    IdeaSummary,
    IdeaVersionOut,
    ProfileUpdate,
)
from idea_schemas.api.gateway import (
    Run as RunOut,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import cache
from .api_models import (
    CacheKey,
    CacheLookup,
    IdeaCreate,
    IdeaRef,
    RunCreate,
    RunPatch,
    UserCreate,
    UserOut,
    UserWithHash,
    VersionCreate,
)
from .db.models import DimensionScoreRow, Idea, IdeaVersion, Profile, Run, User, VerdictRow
from .repositories import IdeaRepo, ProfileRepo, RunRepo, UserRepo, VerdictRepo


class NotFoundError(Exception):
    pass


class ConflictError(Exception):
    pass


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- users


def create_user(s: Session, body: UserCreate) -> UserOut:
    repo = UserRepo(s)
    if repo.by_email(body.email):
        raise ConflictError("email already registered")
    user = User(id=new_id("u"), email=str(body.email).lower(), password_hash=body.password_hash)
    try:
        repo.add(user)
        s.commit()
    except IntegrityError as exc:
        s.rollback()
        raise ConflictError("email already registered") from exc
    return UserOut(id=user.id, email=user.email)


def user_by_email(s: Session, email: str) -> UserWithHash:
    user = UserRepo(s).by_email(email)
    if user is None:
        raise NotFoundError("user")
    return UserWithHash(id=user.id, email=user.email, password_hash=user.password_hash)


# ---------------------------------------------------------------- profiles


def _profile_out(p: Profile) -> StudentProfile:
    return StudentProfile.model_validate(
        {
            "user_id": p.user_id,
            "skills": list(p.skills),
            "hours_per_week": p.hours_per_week,
            "weeks_available": p.weeks_available,
            "team_size": p.team_size,
            "compute": p.compute,
            "goal": p.goal,
            "interests": list(p.interests),
            "profile_version": p.profile_version,
        }
    )


def get_profile(s: Session, user_id: str) -> StudentProfile:
    p = ProfileRepo(s).get(user_id)
    if p is None:
        raise NotFoundError("profile")
    return _profile_out(p)


def put_profile(s: Session, user_id: str, body: ProfileUpdate) -> StudentProfile:
    """Create or replace the profile. Every edit bumps ``profile_version``, which is part of
    every cache key, so later recommendations use the new profile (U1)."""
    if UserRepo(s).get(user_id) is None:
        raise NotFoundError("user")
    repo = ProfileRepo(s)
    p = repo.get(user_id)
    fields = body.model_dump(mode="json")
    if p is None:
        p = repo.add(Profile(user_id=user_id, profile_version=1, **fields))
    else:
        for k, v in fields.items():
            setattr(p, k, v)
        p.profile_version += 1
        p.updated_at = _now()
    s.commit()
    return _profile_out(p)


# ---------------------------------------------------------------- ideas


def create_idea(s: Session, body: IdeaCreate) -> IdeaRef:
    if UserRepo(s).get(body.user_id) is None:
        raise NotFoundError("user")
    idea = Idea(id=new_id("idea"), user_id=body.user_id, title=body.title, origin=body.origin)
    IdeaRepo(s).add(idea, IdeaVersion(idea_id=idea.id, version=1, text=body.text))
    s.commit()
    return IdeaRef(idea_id=idea.id, version=1)


def add_version(s: Session, idea_id: str, body: VersionCreate) -> IdeaRef:
    repo = IdeaRepo(s)
    idea = repo.get(idea_id)
    if idea is None:
        raise NotFoundError("idea")
    v = repo.latest_version(idea_id) + 1
    repo.add_version(
        IdeaVersion(idea_id=idea_id, version=v, text=body.text, change_note=body.change_note)
    )
    idea.updated_at = _now()
    s.commit()
    return IdeaRef(idea_id=idea_id, version=v)


def list_ideas(s: Session, user_id: str) -> list[IdeaSummary]:
    repo, vrepo = IdeaRepo(s), VerdictRepo(s)
    out = []
    for idea in repo.list_for_user(user_id):
        latest = repo.latest_version(idea.id)
        row = vrepo.latest_for_version(idea.id, latest)
        out.append(
            IdeaSummary(
                idea_id=idea.id,
                title=idea.title,
                origin=idea.origin,  # type: ignore[arg-type]
                latest_version=latest,
                latest_verdict=row.verdict if row else None,  # type: ignore[arg-type]
                latest_score=row.score if row else None,
                updated_at=idea.updated_at,
            )
        )
    return out


def list_versions(s: Session, idea_id: str) -> list[IdeaVersionOut]:
    repo, vrepo = IdeaRepo(s), VerdictRepo(s)
    if repo.get(idea_id) is None:
        raise NotFoundError("idea")
    out = []
    for v in repo.versions(idea_id):
        row = vrepo.latest_for_version(idea_id, v.version)
        out.append(
            IdeaVersionOut(
                idea_id=idea_id,
                version=v.version,
                text=v.text,
                change_note=v.change_note,
                created_at=v.created_at,
                verdict=Verdict.model_validate(row.payload) if row else None,
            )
        )
    return out


def idea_owner(s: Session, idea_id: str) -> str:
    idea = IdeaRepo(s).get(idea_id)
    if idea is None:
        raise NotFoundError("idea")
    return idea.user_id


# ---------------------------------------------------------------- runs


def _run_out(r: Run) -> RunOut:
    pending = r.pending or {}
    result = r.result or {}
    return RunOut.model_validate(
        {
            "run_id": r.id,
            "kind": r.kind,
            "status": r.status,
            "idea_id": r.idea_id,
            "version": r.version,
            "created_at": r.created_at,
            "updated_at": r.updated_at,
            "spent_usd": r.spent_usd,
            "budget_usd": r.budget_usd,
            "pending_question": pending.get("question"),
            "pending_approval": pending.get("approval"),
            "verdict": result.get("verdict"),
            "discover": result.get("discover"),
            "error": r.error,
        }
    )


def create_run(s: Session, body: RunCreate) -> RunOut:
    run = Run(
        id=new_id("run"),
        user_id=body.user_id,
        kind=body.kind.value,
        status="queued",
        idea_id=body.idea_id,
        version=body.version,
        budget_usd=body.budget_usd,
        profile_version=body.profile_version,
        rubrics_version=body.rubrics_version,
        request=body.request,
    )
    RunRepo(s).add(run)
    s.commit()
    s.refresh(run)
    return _run_out(run)


def get_run(s: Session, run_id: str) -> RunOut:
    r = RunRepo(s).get(run_id)
    if r is None:
        raise NotFoundError("run")
    return _run_out(r)


def run_owner(s: Session, run_id: str) -> str:
    r = RunRepo(s).get(run_id)
    if r is None:
        raise NotFoundError("run")
    return r.user_id


def patch_run(s: Session, run_id: str, body: RunPatch) -> RunOut:
    r = RunRepo(s).get(run_id)
    if r is None:
        raise NotFoundError("run")
    if body.status is not None:
        r.status = body.status.value
    if body.spent_usd is not None:
        r.spent_usd = body.spent_usd
    if body.clear_pending:
        r.pending = None
    if body.question is not None:
        r.pending = {"question": body.question.model_dump(mode="json")}
    if body.approval is not None:
        r.pending = {"approval": body.approval.model_dump(mode="json")}
    if body.verdict is not None or body.discover is not None:
        result = dict(r.result or {})
        if body.verdict is not None:
            result["verdict"] = body.verdict.model_dump(mode="json")
            _store_verdict(s, r, body.verdict)
        if body.discover is not None:
            result["discover"] = body.discover.model_dump(mode="json")
        r.result = result
    if body.error is not None:
        r.error = body.error
    r.updated_at = _now()
    s.commit()
    s.refresh(r)
    return _run_out(r)


def _store_verdict(s: Session, run: Run, v: Verdict) -> None:
    row = VerdictRow(
        idea_id=v.idea_id,
        version=v.version,
        run_id=run.id,
        verdict=v.verdict.value,
        stability=v.stability.value if v.stability else None,
        score=v.score,
        confidence=v.confidence,
        config_version=v.versions.config,
        rubrics_version=v.versions.rubrics,
        payload=v.model_dump(mode="json"),
    )
    scores = [
        DimensionScoreRow(
            dimension=d.dimension.value,
            score=d.score,
            confidence=d.confidence,
            evidence_ids=list(d.evidence_ids),
            rubric_version=d.rubric_version,
            model=d.model,
            abstained=d.abstained,
            reason=d.reason,
        )
        for d in v.scores
    ]
    VerdictRepo(s).add(row, scores)
    cache.put(
        CacheKey(
            idea_id=v.idea_id,
            version=v.version,
            profile_version=run.profile_version,
            rubrics_version=v.versions.rubrics,
            config_version=v.versions.config,
        ),
        v,
    )


def cache_lookup(k: CacheKey) -> CacheLookup:
    v = cache.get(k)
    return CacheLookup(hit=v is not None, verdict=v)

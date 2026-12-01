"""Repositories: the only code that issues SQL. No business rules here."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db.models import (
    DimensionScoreRow,
    Idea,
    IdeaVersion,
    Profile,
    Run,
    User,
    VerdictRow,
)


class UserRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def add(self, user: User) -> User:
        self.s.add(user)
        self.s.flush()
        return user

    def by_email(self, email: str) -> User | None:
        return self.s.scalar(select(User).where(func.lower(User.email) == email.lower()))

    def get(self, user_id: str) -> User | None:
        return self.s.get(User, user_id)


class ProfileRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def get(self, user_id: str) -> Profile | None:
        return self.s.get(Profile, user_id)

    def add(self, profile: Profile) -> Profile:
        self.s.add(profile)
        self.s.flush()
        return profile


class IdeaRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def add(self, idea: Idea, first: IdeaVersion) -> None:
        self.s.add(idea)
        self.s.flush()
        self.s.add(first)
        self.s.flush()

    def get(self, idea_id: str) -> Idea | None:
        return self.s.get(Idea, idea_id)

    def list_for_user(self, user_id: str) -> list[Idea]:
        return list(
            self.s.scalars(
                select(Idea).where(Idea.user_id == user_id).order_by(Idea.updated_at.desc())
            )
        )

    def latest_version(self, idea_id: str) -> int:
        v = self.s.scalar(
            select(func.max(IdeaVersion.version)).where(IdeaVersion.idea_id == idea_id)
        )
        return int(v or 0)

    def versions(self, idea_id: str) -> list[IdeaVersion]:
        return list(
            self.s.scalars(
                select(IdeaVersion)
                .where(IdeaVersion.idea_id == idea_id)
                .order_by(IdeaVersion.version)
            )
        )

    def add_version(self, version: IdeaVersion) -> IdeaVersion:
        self.s.add(version)
        self.s.flush()
        return version


class RunRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def add(self, run: Run) -> Run:
        self.s.add(run)
        self.s.flush()
        return run

    def get(self, run_id: str) -> Run | None:
        return self.s.get(Run, run_id)


class VerdictRepo:
    def __init__(self, s: Session) -> None:
        self.s = s

    def add(self, row: VerdictRow, scores: list[DimensionScoreRow]) -> VerdictRow:
        self.s.add(row)
        self.s.flush()
        for sc in scores:
            sc.verdict_id = row.id
            self.s.add(sc)
        self.s.flush()
        return row

    def latest_for_version(self, idea_id: str, version: int) -> VerdictRow | None:
        return self.s.scalar(
            select(VerdictRow)
            .where(VerdictRow.idea_id == idea_id, VerdictRow.version == version)
            .order_by(VerdictRow.id.desc())
            .limit(1)
        )

"""Student profile (guide §2.1), stored in M2."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from .common import Compute, Contract, Goal, UserId


class StudentProfile(Contract):
    user_id: UserId
    skills: list[str] = Field(default_factory=list)
    hours_per_week: Annotated[float, Field(gt=0, le=168)]
    weeks_available: Annotated[int, Field(gt=0, le=104)]
    team_size: Annotated[int, Field(ge=1, le=10)] = 1
    compute: Compute = Compute.LAPTOP
    goal: Goal
    interests: list[str] = Field(default_factory=list)
    profile_version: Annotated[
        int, Field(ge=1, description="Bumped on every edit; part of every cache key (M2)")
    ] = 1

    @property
    def available_hours(self) -> float:
        """Total build hours the team has: hours/week x weeks x team size.

        This is the number the Feasibility gate compares the estimated build effort with.
        """
        return self.hours_per_week * self.weeks_available * self.team_size

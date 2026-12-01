"""Fine-tuning dataset line format for M10t (guide 6.1)."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from .common import Contract, Dimension, IdeaId


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(Contract):
    role: Role
    content: str


class TrainingExample(Contract):
    """One JSONL line. ``messages`` is what the trainer sees; the rest is bookkeeping that
    is stripped before training."""

    messages: Annotated[list[ChatMessage], Field(min_length=3, max_length=3)]
    idea_id: IdeaId
    """Split train/test by this, never by row."""
    dimension: Dimension
    hand_checked: bool = False
    """True for the >=60 examples a human checked; those form the evaluation set."""
    labelled_by: str | None = None

    @model_validator(mode="after")
    def _roles(self) -> Self:
        roles = [m.role for m in self.messages]
        if roles != [Role.SYSTEM, Role.USER, Role.ASSISTANT]:
            raise ValueError("messages must be system, user, assistant in that order")
        return self

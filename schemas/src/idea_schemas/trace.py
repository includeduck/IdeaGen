"""Trace record written to M13 for every agent step (guide 2.3, 7)."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from .common import Contract, NonNegFloat, RunId, Timestamp


class TraceKind(StrEnum):
    TOOL_CALL = "tool_call"
    LLM_CALL = "llm_call"
    DECISION = "decision"


class TraceRecord(Contract):
    run_id: RunId
    step_id: Annotated[int, Field(ge=0)]
    parent_step: Annotated[int, Field(ge=0)] | None = None
    agent: str
    """e.g. ``orchestrator``, ``competition_scorer``, ``skeptic``, ``verdict_engine``."""
    kind: TraceKind
    tool: str | None = None
    input: str = ""
    output: str = ""
    tokens_in: Annotated[int, Field(ge=0)] = 0
    tokens_out: Annotated[int, Field(ge=0)] = 0
    cost_usd: NonNegFloat = 0.0
    latency_ms: Annotated[int, Field(ge=0)] = 0
    retries: Annotated[int, Field(ge=0)] = 0
    model: str | None = None
    cache_hit: bool = False
    fallback: bool = False
    """True when the fine-tuned model failed validation and the hosted model was used."""
    blocked_injection: bool = False
    """True when M5/M12 stripped or refused model-directed instructions in this step."""
    error: str | None = None
    ts: Timestamp

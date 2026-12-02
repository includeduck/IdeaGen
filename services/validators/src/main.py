"""M9 Validation agents service: ``POST /assess`` runs the four scorers in parallel."""

from __future__ import annotations

from typing import Annotated

from fastapi import FastAPI
from idea_schemas import Contract, DimensionScore, EvidenceItem, GateInputs, StudentProfile
from idea_schemas.api.internal import Health, Ready
from pydantic import Field

from . import assess as assess_mod


class AssessRequest(Contract):
    """Internal (M3 -> M9)."""

    run_id: str
    title: Annotated[str, Field(min_length=1)]
    text: str
    profile: StudentProfile


class AssessResponse(Contract):
    scores: Annotated[list[DimensionScore], Field(min_length=6, max_length=6)]
    gate_inputs: GateInputs
    evidence: list[EvidenceItem]
    llm_calls: int
    tokens: int
    cost_usd: float = 0.0
    """Model cost of the whole assessment (M9's own calls and M10's), for M3's dollar budget."""


app = FastAPI(title="IdeaGen M9 Validation agents", version="0.4.0")


@app.get("/health")
def health() -> Health:
    return Health(service="validators", version=app.version)


@app.get("/ready")
def ready() -> Ready:
    return Ready(ready=True, checks={})


@app.post("/assess")
def post_assess(body: AssessRequest) -> AssessResponse:
    a = assess_mod.assess(body.run_id, body.title, body.text, body.profile)
    return AssessResponse(
        scores=a.scores,
        gate_inputs=a.gate_inputs,
        evidence=a.evidence,
        llm_calls=a.llm_calls,
        tokens=a.tokens,
        cost_usd=a.cost_usd,
    )

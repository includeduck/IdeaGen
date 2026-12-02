"""FastAPI process wrapper for the M5 fetch service."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from idea_schemas.api.internal import (
    FetchRequest,
    FetchResponse,
    Health,
    LLMRequest,
    LLMResponse,
    Ready,
)

from . import llm
from .fetch import FetchService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    service = FetchService()
    app.state.fetch_service = service
    app.state.llm = llm.LLMProxy()
    yield
    await service.aclose()
    await app.state.llm.aclose()


app = FastAPI(title="IdeaGen Tool Layer", version="1.0.0", lifespan=lifespan)


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(service="tools", version=app.version)


@app.get("/ready", response_model=Ready)
def ready() -> Ready:
    # The hosted model is optional: callers abstain without it, so it does not gate readiness.
    return Ready(ready=True, checks={"fetch_client": True, "hosted_model": llm.configured()})


@app.post("/fetch", response_model=FetchResponse)
async def post_fetch(body: FetchRequest, request: Request) -> FetchResponse:
    service: FetchService = request.app.state.fetch_service
    return await service.fetch(body)


@app.post("/llm/chat", response_model=LLMResponse)
async def post_llm(body: LLMRequest, request: Request) -> LLMResponse:
    """Hosted-model proxy: the API key and the only internet route both live in M5."""
    proxy: llm.LLMProxy = request.app.state.llm
    return await proxy.chat(body)

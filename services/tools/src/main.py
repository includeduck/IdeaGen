"""FastAPI process wrapper for the M5 fetch service."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from idea_schemas.api.internal import FetchRequest, FetchResponse, Health, Ready

from .fetch import FetchService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    service = FetchService()
    app.state.fetch_service = service
    yield
    await service.aclose()


app = FastAPI(title="IdeaGen Tool Layer", version="1.0.0", lifespan=lifespan)


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(service="tools", version=app.version)


@app.get("/ready", response_model=Ready)
def ready() -> Ready:
    return Ready(ready=True, checks={"fetch_client": True})


@app.post("/fetch", response_model=FetchResponse)
async def post_fetch(body: FetchRequest, request: Request) -> FetchResponse:
    service: FetchService = request.app.state.fetch_service
    return await service.fetch(body)

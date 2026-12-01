"""HTTP surface for M11; all verdict logic stays in the pure engine module."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import cast

from fastapi import FastAPI, HTTPException, Request
from idea_schemas import (
    Verdict,
    VerdictConfig,
    VerdictRequest,
    WhatIfRequest,
    load_verdict_config,
)
from idea_schemas.api.internal import Health, Ready

from .engine import decide, whatif

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config" / "verdict.yaml"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    config_path = os.environ.get("VERDICT_CONFIG_PATH", str(DEFAULT_CONFIG.resolve()))
    try:
        app.state.verdict_config = load_verdict_config(config_path)
        app.state.config_error = None
    except Exception as exc:  # startup remains inspectable; /ready makes failure explicit.
        app.state.verdict_config = None
        app.state.config_error = str(exc)
    yield


app = FastAPI(title="IdeaGen Verdict Engine", version="1.0.0", lifespan=lifespan)


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(service="verdict", version=app.version)


@app.get("/ready", response_model=Ready)
def ready(request: Request) -> Ready:
    loaded = getattr(request.app.state, "verdict_config", None) is not None
    if not loaded:
        detail = getattr(request.app.state, "config_error", None) or "configuration is not loaded"
        raise HTTPException(status_code=503, detail=detail)
    return Ready(
        ready=loaded,
        checks={"verdict_config": loaded},
    )


def _config(request: Request) -> VerdictConfig:
    config = getattr(request.app.state, "verdict_config", None)
    if config is None:
        detail = getattr(request.app.state, "config_error", None) or "configuration is not loaded"
        raise HTTPException(status_code=503, detail=detail)
    return cast(VerdictConfig, config)


@app.post("/verdict")
def post_verdict(body: VerdictRequest, request: Request) -> Verdict:
    return decide(body, _config(request))


@app.post("/whatif")
def post_whatif(body: WhatIfRequest, request: Request) -> Verdict:
    return whatif(body, _config(request))

"""Load and validate ``config/verdict.yaml`` (or the ConfigMap mounted in its place)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from .verdict import VerdictConfig

ENV_VAR = "VERDICT_CONFIG_PATH"


def load_verdict_config(path: str | Path | None = None) -> VerdictConfig:
    """Read the verdict config from ``path``, else ``$VERDICT_CONFIG_PATH``.

    Raises ``pydantic.ValidationError`` if the file breaks any rule (weights not adding up
    to 100, T_no >= T_go, ...), so a bad ConfigMap fails at start-up, not mid-request.
    """
    resolved = path or os.environ.get(ENV_VAR)
    if not resolved:
        raise FileNotFoundError(f"pass a path or set {ENV_VAR}")
    with Path(resolved).open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return VerdictConfig.model_validate(data)

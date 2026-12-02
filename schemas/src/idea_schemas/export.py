"""Export JSON Schema files and example fixtures.

    python -m idea_schemas.export            # write schemas/json and schemas/examples
    python -m idea_schemas.export --check    # fail if the committed files are stale (CI)

``json/all.schema.json`` bundles every model under ``$defs``; the UI generates its
TypeScript types from it (json-schema-to-typescript).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter
from pydantic.json_schema import models_json_schema

from . import SCHEMA_VERSION, examples
from .api import gateway, internal
from .cards import CardSource, IdeaCard
from .evidence import EvidenceItem
from .finetune import TrainingExample
from .profile import StudentProfile
from .rubric import Rubric
from .scores import DimensionScore
from .trace import TraceRecord
from .verdict import Verdict as VerdictModel
from .verdict import VerdictConfig, VerdictRequest, WhatIfRequest

ROOT = Path(__file__).resolve().parents[2]  # schemas/

MODELS: list[type[BaseModel]] = [
    # guide section 2
    IdeaCard,
    CardSource,
    StudentProfile,
    EvidenceItem,
    DimensionScore,
    VerdictModel,
    TraceRecord,
    Rubric,
    TrainingExample,
    # M11
    VerdictConfig,
    VerdictRequest,
    WhatIfRequest,
    # internal endpoints
    internal.Health,
    internal.Ready,
    internal.ErrorBody,
    internal.FetchRequest,
    internal.FetchResponse,
    internal.LLMRequest,
    internal.LLMResponse,
    internal.SearchRequest,
    internal.SearchResponse,
    internal.ScoreRequest,
    internal.CheckRequest,
    internal.CheckResponse,
    internal.InputRailRequest,
    internal.InputRailResponse,
    internal.BudgetCheckRequest,
    internal.BudgetCheckResponse,
    internal.RunTrace,
    # public gateway
    gateway.RegisterRequest,
    gateway.LoginRequest,
    gateway.TokenResponse,
    gateway.ProfileUpdate,
    gateway.DiscoverRequest,
    gateway.ValidateRequest,
    gateway.RunCreated,
    gateway.Run,
    gateway.RunEvent,
    gateway.AnswerRequest,
    gateway.ApproveRequest,
    gateway.ChallengeRequest,
    gateway.ChallengeResponse,
    gateway.WhatIfApplyRequest,
    gateway.IdeaSummary,
    gateway.IdeaVersionOut,
    gateway.CompareResponse,
]


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render() -> dict[Path, str]:
    """Return every generated file path -> content."""
    out: dict[Path, str] = {}
    for model in MODELS:
        schema = model.model_json_schema(mode="serialization")
        schema["$id"] = f"https://ideagen/schemas/{SCHEMA_VERSION}/{model.__name__}.json"
        out[ROOT / "json" / f"{model.__name__}.schema.json"] = _dump(schema)

    _, bundle = models_json_schema(
        [(m, "serialization") for m in MODELS], title=f"IdeaGen contracts {SCHEMA_VERSION}"
    )
    out[ROOT / "json" / "all.schema.json"] = _dump(bundle)

    for name, value in examples.ALL.items():
        data = TypeAdapter(type(value)).dump_python(value, mode="json")
        out[ROOT / "examples" / f"{name}.json"] = _dump(data)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if files are out of date")
    args = parser.parse_args(argv)

    files = render()
    stale = [p for p, text in files.items() if not p.exists() or p.read_text("utf-8") != text]
    if args.check:
        for p in stale:
            print(f"stale: {p.relative_to(ROOT)}", file=sys.stderr)
        if stale:
            print("run: python -m idea_schemas.export", file=sys.stderr)
        return 1 if stale else 0

    for p, text in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(files)} files ({len(stale)} changed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

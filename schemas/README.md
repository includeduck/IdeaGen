# idea-schemas: shared contracts (`schemas@v1`)

Every module validates what it receives and sends against these Pydantic v2 models.
Generated JSON Schema lives in `json/` and example payloads in `examples/`.

```powershell
pip install -e "schemas[dev]"                 # from the repo root, inside your venv
python -m idea_schemas.export                 # regenerate json/ and examples/
python -m pytest schemas -q                   # contract tests (also checks generated files are current)
```

| File | What |
|---|---|
| `src/idea_schemas/common.py` | Base `Contract` (rejects unknown fields), id patterns, enums (`Dimension`, `Goal`, `VerdictLabel`, `Gate`, ...) |
| `cards.py`, `profile.py`, `evidence.py`, `scores.py`, `trace.py` | Guide §2 formats |
| `verdict.py` | M11: `VerdictConfig` (the ConfigMap), `VerdictRequest`, `WhatIfRequest`, `Verdict` |
| `rubric.py`, `finetune.py` | Rubric YAML format, fine-tuning JSONL line |
| `api/gateway.py` | Public M1 endpoints (table at the top of the file), SSE `RunEvent` |
| `api/internal.py` | M5 `/fetch`, M6 `/search`, M10 `/score`, M12 `/check` + rails, M13 trace, `/health`, `/ready` |
| `examples.py` | Canonical examples; the verdict ones reproduce brief §5.4 exactly |
| `json/all.schema.json` | Every model in one file; the UI generates TypeScript types from it |

**Changing a contract:** edit the model, run the export, commit both, and get the PR approved by
the other member. Adding an optional field is fine; renaming or removing one breaks the other
member's code, so say so in the PR title.

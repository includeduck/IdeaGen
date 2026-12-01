# Services

One folder per module; each is its own deployable unit with its own Dockerfile and `/health` + `/ready`.
Folders appear when their owner starts the module.

| Folder | Module | Owner | Port (in-cluster) | Main endpoints |
|---|---|---|---|---|
| `gateway/` | M1 API Gateway | Wasay | 8000 | public API (see `schemas/src/idea_schemas/api/gateway.py`) |
| `ui/` | M1 Web UI | Rayyan | 8080 | static React app (nginx), served at `/` by the Ingress |
| `profile/` | M2 Profile, Session, Cache | Wasay | 8000 | internal CRUD for users, profiles, ideas, versions, runs |
| `orchestrator/` | M3 Orchestrator | Wasay | 8000 | start/advance runs, SSE event source |
| `scouts/` | M4 Scout agents | Rayyan | (CronJob `collect`) | `python -m scouts --source all --out cards.jsonl` |
| `tools/` | M5 Tool Layer | Rayyan | 8000 | `POST /fetch` |
| `kb/` | M6 Knowledge Base (+ M6i ingestion) | Wasay | 8000 | `POST /search`, `GET /evidence`, `GET /stats` |
| `analyst/` | M7 Niche and Trend Analyst | Wasay | 8000 | niches, trends, gaps |
| `ideation/` | M8 Idea Generator agents | Wasay | 8000 | ideator, gap analyst, skeptic |
| `validators/` | M9 Validation agents | Wasay | 8000 | four scorers |
| `scorer/` | M10 Scoring Model | Wasay | 8000 | `POST /score` |
| `verdict/` | M11 Verdict Engine | Rayyan | 8000 | `POST /verdict`, `POST /whatif` |
| `critic/` | M12 Critic and Guardrails | Rayyan | 8000 | `POST /check`, `/rail/input`, `/budget/check` |
| `agentops/` | M13 AgenticOps | Wasay | 8000 | `POST /trace`, `GET /runs/{id}/trace` |

Batch jobs live in `jobs/`: `ingestion/` (M6i, Wasay), `finetune/` (M10t, Rayyan), `evaluation/` (M13 harness, Wasay).

## Layout inside a Python service

```
services/<name>/
  Dockerfile          multi-stage, non-root, python:3.12-slim (guide §4.4)
  .dockerignore
  requirements.txt    pinned; includes ../../schemas
  src/main.py         FastAPI app: routes only
  src/...             services / repositories / pure logic
  tests/
```

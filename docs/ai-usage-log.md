# AI-usage log

| Date | Tool | What we asked for | What we changed | Why |
|---|---|---|---|---|
| 2026-12-01 | Claude Code | Draft implementation plan and 60/40 work split from the project PDFs; initial repo setup | _to fill after review_ | |
| 2026-12-01 | Claude Code | Pydantic models for all guide §2/§3 contracts, verdict config, examples, JSON Schema export, contract tests; Rayyan handoff | _to fill after review_ | |
| 2026-12-01 | Claude Code | Repo scaffold (CODEOWNERS, templates, compose, k3d + Calico) and M2 SQLAlchemy models + Alembic migration + tests | _to fill after review_ | |
| 2026-12-02 | Codex | Implement Person 2 Day 2 M11 completion, M5 fetch foundation, M4 scout adapters, six rubric drafts, UI verdict path, PR checks, and handoff updates | Implemented schema-backed code, tests, mock UI, and CI updates; retained M9 feature identifiers as pending review | Complete the assigned Day 2 slice against frozen contracts and provide reproducible checks |
| 2026-12-01 | Claude Code | Day 2 thin slice: M2 internal API + Redis cache, gateway (auth, SSE, rate limits, metrics), orchestrator stub, Dockerfiles, k8s manifests, deploy/smoke/rollback scripts, Jenkins as code + Jenkinsfile | _to fill after review_ | |
| 2026-12-02 | Claude Code | Day 3: M6 KB (hybrid search + rerank, ingestion, evidence/stats), Dockerfiles for all modules, UI/KB/CronJob/NetworkPolicy manifests, gateway /evidence, 10 retrieval queries **and their relevance labels**, eval harness, baseline, DDR 0002 | _to fill after review_ (labels marked "human check pending" in eval/retrieval/queries.yaml) | |
| 2026-12-02 | Codex | Implement Person 2 Day 4/5 UI flows, M10t tuning-set leakage guard, regression tests, and owned CI checks | Added schema-backed Validate, what-if/challenge, history/compare and insufficient-evidence behavior; added explicit tuning-ID exclusion and coverage tests; expanded owned CI paths | Finish independent UI/data validation work while preserving partner boundaries and recording unavailable data/model dependencies |
| 2026-12-02 | Claude Code | Day 4: M5 hosted-model proxy (schema change), M10 scorer, M9 four parallel scorers, M13 traces/metrics/replay, M3 Validate state machine with budgets, live agent events in the gateway, M7 niches/trends/gaps, KB OOM fix with measured limits | _to fill after review_ | |

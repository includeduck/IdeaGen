# Person 2 Implementation Plan

**Project:** IdeaGen: Idea Generator with Go / No-Go (CS4032 Software Construction and Development)
**Prepared:** 2026-12-01
**Owner:** Syed Muhammad Rayyan Hassan (24I-3000)

## Evidence and requirement labels

- **Assignment requirement** means an explicit requirement in `Project.pdf` or `Project_Guide.pdf`.
- **Pair plan** means the latest ownership or schedule decision in [`docs/IMPLEMENTATION_PLAN.md`](../IMPLEMENTATION_PLAN.md), merged through PR #1 on 2026-12-01.
- **Repository fact** means something observed in the current checkout or GitHub repository.
- **Planning detail** means an implementation or verification suggestion derived from those sources, not an additional assignment requirement.

The assignment describes the whole two-person product. This plan schedules only Person 2's assigned scope and the explicitly shared deliverables. It does not reassign Person 1's modules.

## Project overview

IdeaGen is a web product that collects public startup/product evidence, organizes it into niches and trends, recommends profile-aware project ideas (Discover), and validates a submitted or generated idea (Validate). The result is a traceable `GO`, `PIVOT`, `NO-GO`, or `INSUFFICIENT EVIDENCE` decision with sources, gates, six dimension scores, confidence, stability, and possible changes. The architecture uses multiple independently deployable services, a RAG knowledge base, scoring agents, a deterministic verdict engine, guardrails, observability/evaluation, CI/CD, and Kubernetes. The LLM supplies evidence-backed scores; it must not decide the verdict (`Project.pdf`, §§1–5, pp. 1–6).

The assignment lists U1–U10 user flows and module requirements in `Project.pdf`, §§2 and 4, pp. 2–4. The guide supplies minimum data contracts and API names (`Project_Guide.pdf`, §§2–3, pp. 1–3), setup/security rules (§§4–5), fine-tuning (§6), behavior evaluation (§7), CI/CD (§8), Kubernetes (§9), verdict tuning (§10), and submission templates (§11), pp. 3–8.

## Assignment requirement-to-owner map

The initial audit found all implementation rows not started in the observed checkout. During the later Day 1 session, the M11 internal core and its tests were added; the shared contract, CI workflow and UI scaffold remain pending. See [`handoff.md`](../../handoff.md) for the latest status. This does not rule out Person 1's unpushed work. Owners come from the latest pair plan. “Verify” names the evidence needed for completion.

| Requirement and evidence | Owner | Status / remaining work | Dependency or integration | Completion verification |
|---|---|---|---|---|
| U1 sign-up/login and saved editable profile (`Project.pdf` §2) | Shared: Rayyan UI; Wasay gateway/profile | Not started; build UI and persistence/auth backend. | Schema, auth and profile endpoints. | Component/API tests show register/login, save/edit, and profile affects recommendations. |
| U2 profile-aware Discover ideas and ranked verdicts (`Project.pdf` §2) | Shared: Rayyan UI; Wasay M3/M6/M7/M8/M9/M11 integrations | Not started; implement UI and backend workflow. | Niche, KB, ideation, scoring and verdict contracts. | Integrated Discover returns ranked ideas, verdict cards and reasons; tests with fixtures. |
| U3 live agent/tool/spend progress (`Project.pdf` §2) | Shared: Rayyan UI; Wasay gateway/orchestrator/AgenticOps | Not started. | SSE/WebSocket event schema and trace/spend source. | UI test for event stream plus integrated progress demonstration. |
| U4 approve/decline expensive search with cost and wait (`Project.pdf` §2) | Shared: Rayyan UI; Wasay M3/M1 backend; M12 rail | Not started. | Budget/approval contract and threshold behavior. | Tests confirm request pauses and records user choice above budget. |
| U5 Validate idea, ask only material clarifications (`Project.pdf` §2) | Shared: Rayyan UI; Wasay gateway/orchestrator/scorers; Rayyan M11/M12 | Not started. | Intake/profile/evidence/question contract. | Integrated flow and fixtures show questions only when decision-relevant, then verdict. |
| U6 verdict card with verdict/gates/scores/evidence/weights/confidence/stability (`Project.pdf` §2) | Shared: Rayyan UI; Wasay services; Rayyan M11 | Not started. | Stable verdict/evidence JSON. | UI component tests assert all required fields and evidence links render. |
| U7 smallest what-if and apply to version 2 (`Project.pdf` §2) | Shared: Rayyan UI/M11; Wasay scoring/orchestration | Not started. | `/whatif`, rescoring and version persistence contracts. | Engine tests plus UI/integration prove applied change creates v2 and recomputes. |
| U8 Challenge evidence-backed claim (`Project.pdf` §2) | Shared: Rayyan UI/M12/M11; Wasay M8/orchestrator | Not started. | Claim/evidence and accepted-objection score adjustment contract. | Fixture test shows supported objection adjusts matching score; unsupported is discarded. |
| U9 history and compare (`Project.pdf` §2) | Shared: Rayyan UI; Wasay M2/gateway | Not started. | Version/history/compare endpoints. | Component/integration tests show saved versions and comparison across six dimensions. |
| U10 explain INSUFFICIENT EVIDENCE without guessing (`Project.pdf` §2, §5) | Shared: Rayyan UI/M11; Wasay evidence/scoring services | Not started. | Gate/confidence reasons in verdict contract. | Tests show missing evidence/reason rendered and no guessed scores/verdict. |
| M1 UI + API gateway (`Project.pdf` §4, p. 3; guide §3) | Split: Rayyan UI; Wasay backend | Not started. | Shared schemas, auth, endpoints, SSE and runtime API address. | U1–U10 UI component/integration coverage; gateway endpoint tests by Wasay. |
| M2 profile/session/cache; Postgres migrations, version-aware Redis keys, visible cache hits (`Project.pdf` §4, p. 3) | Wasay | Not started. | M1/M3 and data contracts. | Migrations, API tests and cache-key/hit tests by owner. |
| M3 Discover/Validate testable state machines, parallel work, retries/timeouts, budgets, selective rerun and traces (`Project.pdf` §4, p. 3) | Wasay | Not started. | M2, M4–M12 contracts. | Workflow/behavior tests and trace/budget replay evidence by owner. |
| M4 at least 3 sources; scheduled/on-demand, per-source limits/failure handling, internet through M5 (`Project.pdf` §4, p. 3) | Rayyan | Not started. | M5 interface and source permission/rate policy. | Fixture tests for three adapters, failure isolation and proof all fetches use M5. |
| M5 controlled egress: connectors, allow-list, rate limits, robots, cache, sanitizer; NetworkPolicy (`Project.pdf` §4, p. 3) | Split: Rayyan tool service; Wasay NetworkPolicy/platform | Not started. | Source policy and Wasay deployment labels/network setup. | M5 fixture tests; Wasay demonstrates enforced default-deny policy and egress test. |
| M6 RAG hybrid/reranked retrieval, filters, IDs, freshness/coverage and 20-query quality evaluation (`Project.pdf` §4, p. 3) | Wasay; shared 10 queries each | Not started. | Card corpus, vector/index and query set/baseline. | Retrieval metrics over 20 queries and evidence ID/filter tests. |
| M6i dedupe/chunk/embed/index repeatably; >=1,500 cards from >=3 sources (`Project.pdf` §4, p. 4) | Wasay | Not started. | M4 output and M6 storage. | Repeat-run dedupe plus source/card count evidence. |
| M7 named niches, monthly trends and gaps to M8/M9 (`Project.pdf` §4, p. 4) | Wasay | Not started. | M6 cards with dates/features. | Trend/gap outputs and downstream integration evidence. |
| M8 ideator/gap analyst/skeptic, <=3 debate rounds, evidence per idea (`Project.pdf` §4, p. 4) | Wasay | Not started. | M3/M6/M7/M12. | Behavior tests show evidence citations and defeated ideas dropped. |
| M9 four rubric-specific parallel scorers; features/model judgment; evidence IDs or abstention (`Project.pdf` §4, p. 4) | Wasay; Rayyan drafts rubrics | Not started. | M6/M7/M10 and rubric review. | Each output schema/evidence behavior tested; parallel execution evidence. |
| M10 separate 1B–3B fine-tuned scoring model, hosted fallback and comparison (`Project.pdf` §4, p. 4) | Wasay serving; Rayyan M10t pipeline | Not started. | M10t artifact, model API and cluster. | Wasay verifies serving/fallback; Rayyan verifies data/training/evaluation criteria below. |
| M10t >=300 examples, >=60 hand checked, split by idea, documented LoRA/QLoRA and three-model comparison (`Project.pdf` §4, p. 4; guide §6) | Rayyan | Not started. | M6 export, hosted labeling access and Colab/Kaggle GPU. | Dataset audit, split leakage audit, run settings and measured held-out comparison. |
| M11 deterministic gates/weights/thresholds/config; confidence, sensitivity and what-if; required tests (`Project.pdf` §5; guide §3) | Rayyan | **Partially complete:** internal gate/weighted-score/threshold core and 17 unit tests added; confidence, challenge adjustment, sensitivity, what-if and shared-schema integration remain. | Frozen score/profile/config contract from Wasay; no schema PR was visible at Day 1 sync. | Current internal tests pass on Python 3.14.7; after contract freeze, add integration and remaining M11 tests, including sensitivity/what-if and exact §5.4 example. |
| M12 claim check, injection defense, input rail and above-budget approval (`Project.pdf` §4, p. 4) | Rayyan | Not started. | Evidence IDs and M3 approval semantics. | Supported/unsupported, poisoned-page, input and budget tests. |
| M13 trace/replay, budgets, registries, evaluation/drift/dashboard (`Project.pdf` §4, p. 4; guide §7) | Wasay | Not started. | All service trace events and cluster/platform. | Replay, budget, evaluation, drift and dashboard evidence by owner. |
| M14 GitHub PR CI, Jenkins delivery, Docker image per module, Kubernetes deployment/rollbacks (`Project.pdf` §4, p. 4) | Split: Rayyan GitHub Actions; Wasay Docker/Jenkins/Kubernetes | Not started. | Owned tests, image contexts, manifests, registry and cluster. | Guide §8.1 PR checks by Rayyan; delivery/deploy/rollback evidence by Wasay. |
| Data ethics, privacy, official/allowed sources, robots/rates, no secrets (`Project.pdf` §1.3; guide §5) | Both; Rayyan M4/M5 | Not started. | Source-specific policies and secret handling. | Code/config review, fixtures and no-secret diff checks. |
| Repo/readme, <=10-page report (screenshots excluded), required screenshots, AI log, >=3 decision records, signed contribution table (`Project.pdf` §6) | Shared; Wasay assembles report; Rayyan prepares own evidence/sections | Not started. | Integrated app, actual CI/model/cluster evidence, Git history and both signatures. | Submission checklist; report length; screenshot inventory; contribution table matches commits and is signed. |

**Technology and deadline evidence:** The pair plan specifies Python 3.12/FastAPI/Pydantic v2 for backend, React/Vite/TypeScript for UI, Postgres 16/pgvector, Redis 7, Docker, Kubernetes/k3d with Calico, Jenkins, Prometheus/Grafana, and GitHub Actions (`docs/IMPLEMENTATION_PLAN.md` §§2–4). Submission through GCR is due **2026-12-06** per pair plan §4 and assignment submission section. This is the planned stack; the checked-out code has no scaffold yet.

## Acceptance criteria relevant to Person 2

These are explicit assignment criteria, not new features:

- **M1 UI:** runtime-configurable API address; login/profile; Discover and Validate interactions; live progress, approval and clarification flows; verdict card, what-if, challenge, history/compare, and insufficient-evidence views; component tests. See `Project.pdf` §2 and module M1, pp. 2–3; `docs/IMPLEMENTATION_PLAN.md` §2.2.
- **M4 scouts:** at least three public sources, scheduled and on-demand entrypoints, per-source rate limits/failure handling, and all internet access through M5. See `Project.pdf` module M4, p. 3; guide §5, p. 4; pair plan §2.2.
- **M5 tool layer:** `/fetch`, domain allow-list, rate limits, robots.txt, cache, back-off and sanitization of model-directed instructions. See `Project.pdf` module M5, p. 3; guide §§3, 5, pp. 2, 4.
- **M11 verdict engine:** deterministic plain code, hard gates before score, configured weights/thresholds, confidence, sensitivity/BORDERLINE and what-if; tests for each gate, threshold edge, sensitivity and what-if, including the exact worked example. See `Project.pdf` §5, pp. 4–6; guide §§2.3, 3, p. 2.
- **M12 critic/guardrails:** claim/evidence checking, fetched text treated as data, input rail and approval above budget. See `Project.pdf` module M12, p. 4; guide §§5, 7, pp. 4–5.
- **M10t fine-tuning:** reproducible scripts/data for at least 300 idea/evidence/dimension examples across six dimensions and score levels; at least 60 human-checked labels; split by idea; train LoRA/QLoRA on a 1B–3B model using Colab/Kaggle; document settings; compare base/fine-tuned/hosted against held-out examples and report a case where tuning did not help. See `Project.pdf` module M10, p. 4 and submission §6, p. 6; guide §6, pp. 4–5.
- **GitHub Actions (M14 portion):** PR checks for lint/type checks, verdict tests, UI component tests, retrieval quality gate, Docker build/scan and manifest validation. This ownership is explicit in pair plan §§2.2–2.3 and schedule §4; the full CI requirement is `Project_Guide.pdf` §8.1, p. 5.
- **Shared work:** Rayyan drafts six versioned rubrics; Wasay reviews them. Each member contributes 10 of the 20 retrieval queries. Both label verdict-tuning ideas independently and resolve differences. Each writes their own report sections and AI-usage entries; Wasay assembles. Both contribute to decision records/screenshots and sign a contribution table matching Git history. See pair plan §§2.3–4 and guide §§10–11, pp. 7–8.

## Repository and coordination audit

- Repository: [`README.md`](../../README.md) identifies IdeaGen and the two students. [`docs/IMPLEMENTATION_PLAN.md`](../IMPLEMENTATION_PLAN.md) is the latest detailed ownership source and fixes the six-day schedule to 1–6 Dec 2026.
- Current checkout is clean at audit start on `main`, commit `15d4c16` (merge PR #1), tracking `origin/main`. Remote `origin` is `https://github.com/includeduck/IdeaGen.git`.
- GitHub inspection: public repository `includeduck/IdeaGen`; PR #1, “docs(plan): compress timeline to 6 Dec deadline,” is merged and authored by Muhammad Wasay Tariq. No issues were listed. No source-code PRs or implementation commits are present in the available history. No other remote branches were listed locally beyond `main` and the merged PR branch ref.
- At the initial audit, tracked project files were `README.md`, the two PDFs, `docs/IMPLEMENTATION_PLAN.md`, and `docs/ai-usage-log.md`; no services, jobs, schemas, rubrics, CI workflow, tests, or handoff existed. The Day 1 execution subsequently added only the isolated M11 core and tests; see [`handoff.md`](../../handoff.md). This repository state does not rule out Person 1's unpushed or external work.
- [`docs/ai-usage-log.md`](../../docs/ai-usage-log.md) contains an existing entry saying Claude Code drafted the initial plan. Preserve it; do not overwrite another member's note.
- New work is on branch `docs/person-2-audit-plan`; no commit or push has been made.

## Confirmed ownership and scope boundary

| Owner | Confirmed work | Source |
|---|---|---|
| Person 2: Syed Muhammad Rayyan Hassan (24I-3000) | M1 web UI only; M4 scouts; M5 tool layer; M10t fine-tuning pipeline; M11 verdict engine; M12 critic/guardrails; M14 GitHub Actions. Draft six rubrics, 10 retrieval queries, own report/AI-log/decision-record contributions. | `docs/IMPLEMENTATION_PLAN.md` §§2.2–2.3, 10 |
| Person 1: Muhammad Wasay Tariq (24I-3071) | M1 API gateway backend, M2, M3, M6/M6i, M7, M8, M9, M10 model serving, M13, M14 Docker/Kubernetes/Jenkins and platform work. Reviews Rayyan's rubrics and assembles report. | `docs/IMPLEMENTATION_PLAN.md` §§2.1–2.3, 10 |
| Shared | Independent human verdict labeling and reconciliation; 20 retrieval queries (10 each); report/screenshots/design records/contribution table with member-authentic authorship and review. | `docs/IMPLEMENTATION_PLAN.md` §§2.3–4; guide §§10–11 |

**Explicit exclusions:** Person 2 will not take over the gateway backend, profile/cache database, orchestrator, knowledge base/ingestion, niche analyst, ideation/validation agents, scoring model serving, AgenticOps, Docker/Kubernetes/Jenkins deployment, or report assembly. Person 2 will make only the minimum contract-level integration changes needed for the owned modules, with coordination first when shared files/interfaces are affected.

## Person 2 gap analysis

Status is based on the checked-out files as of 2026-12-01. Dependencies on Person 1 remain unverified until he responds in the handoff or the repository changes.

| Work | Status | Remaining work / owner | Dependencies and verification |
|---|---|---|---|
| M1 UI | Not started | Rayyan: React/Vite/TypeScript user flows U1–U10 and component tests. | Need Wasay's schema/API contract and gateway/SSE availability; initially use schema-aligned MSW fixtures. Verify component tests and manual flow against mock, then integrated API. |
| M11 Verdict Engine | Partially complete | Rayyan: internal hard gates, weighted score, starting thresholds/floor and 17 unit tests are in place. Confidence, challenge adjustment, sensitivity, BORDERLINE, what-if, and integration with the frozen shared contract remain. | Need Wasay's schema package/tag and score/profile/config fields before wiring the internal core to an endpoint. Verify current tests, then all remaining required rules and `Project.pdf` §5.4 against the frozen contract. |
| M5 Tool Layer | Not started | Rayyan: FastAPI fetch boundary, allow-list, robots, rate controls/cache/back-off/sanitizer and fixture tests. | M4 consumes it; coordinate service contract and deployment labels with Wasay. Verify allowed/blocked domains, robots/rate/cache/error/sanitizer cases without live scraping. |
| M4 Scout agents | Not started | Rayyan: three public sources (planned HN, GitHub, YC directory), CLI/CronJob entrypoint, source failure handling; all requests through M5. | M5 interface first; credential/key decisions for optional sources. Verify fixtures and each source's isolated failure. |
| M12 Critic/guardrails | Not started | Rayyan: `/check`, claim-to-evidence support, injection defense, input rail, above-budget approval rule and poisoned-page fixtures. | Need evidence/trace/API contract and orchestration approval semantics from Wasay. Verify poisoned text remains inert and decisions are evidence-linked. |
| M10t fine-tuning | Not started | Rayyan: dataset builder, hand-check at least 60, split by idea, Colab/Kaggle notebook/scripts, settings, merge/export and evaluation comparison. | KB JSON export from Wasay is planned for Day 3 evening; safe initial alternative is the pair-plan's 50-card sample only for script development, not final acceptance. Never use labeled tuning ideas for training. Verify counts, split integrity, settings and evaluation table. |
| M14 GitHub Actions | Not started | Rayyan: PR workflow and gates, expanding as owned tests/retrieval gate/platform files arrive. | Coordinate with Wasay on paths, Docker contexts and manifest locations. Verify each workflow job on PR; branch protection is external and must be confirmed separately. |
| Six rubrics / 10 retrieval queries | Not started | Rayyan drafts six versioned rubric files and 10 of 20 queries; Wasay reviews rubric anchors/features against M9. | Contract and dimension features from Wasay/M9. Verify each dimension has anchors 0–5 and examples per level; measure query gate against agreed baseline. |
| Human-labeled verdict set | Not started | Shared: each labels independently, then reconcile differences; keep identities and decisions truthful. | Need agreement on set format and review method. Verify labels are never fed to training and confusion matrices can be reproduced. |
| Report, records, screenshots, contribution table | Not started | Rayyan prepares only own module sections/evidence, own AI-log entries and assigned decision records/screenshots; both sign authentic contribution table; Wasay assembles. | Requires integrated system and actual measured outputs. Do not fabricate results/screenshots. Verify report against submission checklist and Git history. |

**Day 1 hold:** No approved UI scaffold/package path or frozen shared schema/API was visible during synchronization. The UI/MSW shell and shared GitHub Actions workflow are therefore **Blocked pending Wasay's response** to the interface/path questions in [`handoff.md`](../../handoff.md). No shared contract or workflow was guessed.

**Broken/correction-needed:** No owned implementation exists to classify as broken. The README's “Rayyan Hasan” short name differs from the requested full identity; use **Syed Muhammad Rayyan Hassan (24I-3000)** only where an artifact needs a name, and ask the pair to confirm report/contribution-table spelling before final submission. Do not change the existing README on this planning branch without agreement.

## Ordered tasks and integration plan

| Order / task | Purpose and expected outcome | Dependencies | Likely files (planning targets; confirm actual scaffold first) | Owner | Verification |
|---|---|---|---|---|---|
| 0. Sync contracts and ownership | Confirm Wasay's progress, schemas/API, repo access, and shared-file boundaries before code. | Response from Wasay; latest handoff and branch state. | `handoff.md`; schemas owned by Wasay; branch/PR links. | Rayyan + Wasay | Written decisions in handoff; no duplicate work. |
| 1. Local and CI foundation | Establish small testable UI/backend environments and initial PR checks. | Repo invite/access and agreed Python/Node versions; Wasay creates shared service scaffold. | `.github/workflows/pr-checks.yml`; `services/ui/`; `services/verdict/`; dev requirements/config. | Rayyan | Workflow syntax and each available job; UI and M11 test commands. |
| 2. M11 core | Build deterministic core matching the documented verdict rules. | Stable score/profile/config contract from guide and schemas; agree endpoint payload with Wasay. | `services/verdict/`, `config/thresholds.yaml` or agreed equivalent, tests. | Rayyan | Unit tests for all gates, threshold edges, confidence, score, challenge, sensitivity, what-if and worked example. |
| 3. M5 then M4 | Provide safe, bounded public fetch capability and use it for three scouts. | Service boundaries and source policy; only official APIs/allowed pages. | `services/tools/`, `services/scouts/`, fixtures/tests. | Rayyan | Offline fixtures cover allow/deny, robots, throttling/cache/backoff, sanitizer and per-source failure; demonstrate scouts call M5 only. |
| 4. Rubrics + M12 | Make scoring criteria explicit and block unsupported/manipulative claims. | Wasay/M9 computed features; M5 sanitization and shared evidence contract. | `rubrics/*.yaml`, `services/critic/`, tests/fixtures. | Rayyan; Wasay reviews rubrics | Six rubrics have 0–5 anchors/examples; M12 tests supported/unsupported claims, injection, input rail and budget approval. |
| 5. M1 UI | Expose user flows against mock first, then the live gateway as integration permits. | Schema/API contract, M11 verdict JSON, gateway SSE and auth. | `services/ui/` (Vite components, MSW handlers, Vitest tests). | Rayyan | Component tests for U1–U10; runtime API address; mock and integrated flow. |
| 6. M10t data/training/evaluation | Produce reproducible examples and a measured comparison without consuming the tuning set as training data. | Wasay's KB export, hosted-model access for draft labels, Colab/Kaggle GPU, released model handling. | `jobs/finetune/`, data manifests/JSONL (exclude secrets), settings and results documentation. | Rayyan | >=300 examples, >=60 hand-checked, idea-disjoint split, six-dimension coverage; compare model metrics/cost/latency and document an adverse case. |
| 7. CI completion and integration | Gate the owned modules in PRs and consume real contracts/services. | M1–M12 tests, retrieval baseline, Docker contexts/manifests from Wasay. | `.github/workflows/pr-checks.yml`; retrieval eval path agreed with Wasay. | Rayyan; Wasay supplies other-owned inputs | CI checks correspond to guide §8.1; failures block; retrieval score gate baseline is documented. |
| 8. Shared evaluation and submission evidence | Tune only with the jointly labeled set; contribute honest report/evidence and close handoffs. | Integrated system, both labels, cluster/screenshots, actual CI/model results. | `eval/`, `docs/report/` own section, `docs/decisions/`, `docs/ai-usage-log.md`, contribution table. | Shared; Rayyan owns own contributions | Reproducible confusion matrices, no fabricated evidence, report <=10 pages excluding screenshots, signed contribution table matches Git history. |

### Integration contracts to confirm before touching shared files

1. Wasay owns schemas and backend endpoints; Rayyan consumes the accepted schema tag/commit. Confirm `schemas@v1` and exact import/package path before implementing M11, UI mocks, M12, or M10t.
2. Confirm M11 input/output/config locations and whether the planned `POST /verdict` and `/whatif` live as a standalone service or callable Python package.
3. Confirm M5 `/fetch` request/response and error shape before M4 work; confirm how Wasay's scouts ingestion expects card fields.
4. Confirm M12 claim-check contract and M3 approval-above-budget signal before wiring challenge/approval UI flows.
5. Confirm UI auth/profile/history endpoints and SSE event schema; use MSW only until the real gateway is ready.
6. Confirm M6 JSON export format and delivery date/location; use sample data only for builder development until verified full export arrives.
7. Confirm owners for shared `rubrics/`, retrieval evaluation baseline/query format, and the planned Day 5 `config/thresholds.yaml` merge-conflict exercise. This conflict exercise is a pair-plan workflow activity, not permission to overwrite another person's edits.

## Environment and setup status

| Item | Observed here | Classification / action |
|---|---|---|
| Python | 3.14.7 available; `pypdf` installed. FastAPI, Pydantic and pytest were not importable at audit time. | Can complete after safe project-local setup. Pair plan and guide target Python 3.12; install/use 3.12 in a project venv if available rather than changing system Python. |
| Node/npm | Node 24.15.0 and npm 11.12.1 available. | Can complete UI after scaffold/dependencies arrive; pin/use project-supported versions. |
| Docker | Docker CLI 29.3.1 present; daemon did not respond to `docker info`. | Docker-backed local tests/builds blocked until Desktop/daemon starts. No settings or system changes made. |
| Kubernetes | `kubectl` client 1.34.1 available; `kind`, `k3d`, Jenkins and pytest commands were not found. | Full cluster and Jenkins verification belongs to Wasay's full-dev-machine scope. Rayyan can validate manifests in CI when paths/tool setup are provided. |
| Git/GitHub | Git and `gh` available; authenticated as `rayyanhasan899`; public repo readable. | Can create branches/PRs; do not push, create PRs, alter protection settings, or change remote state without the agreed workflow/user instruction. |
| Credentials/external services | No project API keys, hosted model credential, or Colab/Kaggle session was inspected or assumed. | M10t label drafting/training requires authorized service access; never put keys in Git. Use hosted fallback only when configured. |
| Source tree | No service code, manifests or tests yet. | Implementation can begin only after sync/scaffold; do not infer nonexistent paths as established interfaces. |

## Risks, uncertainties, and decisions

- **High:** Work split and day schedule are in a pair-authored planning document. There was no `handoff.md` or implementation evidence at audit start; this audit created the handoff. Confirm Wasay's current unpushed/in-progress work before starting overlapping contracts or shared files.
- **High:** The entire six-day window ends 2026-12-06. As of 2026-12-01, schedule is compressed; priority and cut decisions must preserve explicit assignment minimums. The plan's documented cut order (§4) allows polish reduction, not dropping required features.
- **High:** Wasay's schemas/API/SSE and KB export are prerequisites to faithful integration. Stub/mock work is valid only for development and must be replaced or contract-checked before acceptance.
- **Medium:** Project plan calls M4 source set “HN + GitHub + YC directory”; ensure each is a permitted public source and access path. Optional sources that require keys are not required if the three planned sources work.
- **Medium:** M10t requires external GPU and model access. Training or release upload may need Wasay/user support if those accounts are unavailable. Local 8 GB constraints are documented in pair plan §7, not re-proven by this audit.
- **Medium:** Current checkout is Python 3.14, while project targets Python 3.12. Dependencies and inference/runtime behavior may differ; target 3.12 for project CI when safe.
- **Unclear:** Confirm full name spelling in report/contribution table; README currently uses “Rayyan Hasan” while the user prompt gives “Syed Muhammad Rayyan Hassan.”
- **Unclear:** Confirm branch protection and required PR checks. The plan says main is protected, but no settings were changed or validated in this audit.

## Six-day allocation (honest to the pair plan)

| Date | Focus | Owner and outcome |
|---|---|---|
| Day 1 — Tue 2026-12-01 | Sync/access and setup; initial PR workflow, M11 core/tests, UI skeleton/mock. | Rayyan. Schema review/access from Wasay is a prerequisite. |
| Day 2 — Wed 2026-12-02 | M5 fetch boundary; M4 three scouts; finish M11; draft six rubrics; UI verdict card. | Rayyan; Wasay provides schema/service contracts. |
| Day 3 — Thu 2026-12-03 | M5 sanitizer/poison fixtures; M12; CI expansion; UI Discover/live progress/approval/questions; 10 retrieval queries; M10t dataset builder against sample/export. | Rayyan; real KB export planned from Wasay by evening. |
| Day 4 — Fri 2026-12-04 | M10t human review/split/Colab training; UI what-if/challenge; behavior tests. | Rayyan; hosted access and GPU session required. |
| Day 5 — Sat 2026-12-05 | Model comparison/release if ready; UI history/compare/insufficient-evidence and tests; shared label/reconciliation; apply agreed thresholds; CI/screenshots. | Rayyan + shared; do not invent merge conflict or threshold values—follow pair decision and review. |
| Day 6 — Sun 2026-12-06 | Integration/regression and acceptance evidence; own report section, decision record(s), AI log, screenshots; contribution table and mandatory handoff closure. | Rayyan for own deliverables; Wasay assembles report and provides platform evidence. |

The schedule is the pair plan's allocation, not a claim that any task is completed. If actual work is behind, record the exact acceptance gap and owner in the handoff and follow the pair plan's stated cut order.

## Mandatory Person 1 handoffs / questions

The audit created [`handoff.md`](../../handoff.md) as the repository's coordination channel because none existed. The following are **Pending** Person 1 response before dependent integration:

1. Confirm current scaffold, unpushed changes, and files/interfaces he is actively editing or reserving.
2. Provide schema contract/tag/commit and exact M11/M5/M12/UI/SSE interfaces; identify integration branch/PR expectations.
3. Confirm M6 export format, sample/full delivery timing, and whether M4 output is ingested directly or through another module.
4. Confirm shared rubric review, retrieval query/eval baseline ownership, human-label format/reconciliation, and the planned threshold-conflict exercise.
5. Confirm whether Person 2 has repository invite/branch protection access and how to verify required checks; no remote settings were modified.
6. Confirm correct full-name attribution for report and signed contribution table.

Until answered, safe independent work is limited to audit/planning, local environment setup, and implementation isolated behind documented guide contracts or mocks. Do not modify Wasay-owned files or invent a shared interface.

## Verification and completion reporting

Each implementation task must run relevant tests/builds and report actual outcomes (pass/fail/skipped/not runnable). Do not claim runtime or cluster verification from static inspection. Before a PR, inspect `git diff` for scope and accidental changes, update the handoff with exact paths and evidence, and request the other member's review through the agreed repository workflow. Final acceptance must trace the UI and owned service tests to the guide/brief criteria and distinguish missing external/cluster evidence from code status.

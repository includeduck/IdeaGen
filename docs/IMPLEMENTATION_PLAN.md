# Implementation Plan: Idea Generator with Go / No-Go

CS4032 Software Construction and Development, semester project.
Source documents: [`Project.pdf`](../Project.pdf) (what to build) and [`Project_Guide.pdf`](../Project_Guide.pdf) (how).

| Member | Roll no. | GitHub | Share | Machine |
|---|---|---|---|---|
| Muhammad Wasay Tariq | 24I-3071 | includeduck | **60%** | Full dev machine: runs the whole cluster, Jenkins, model server |
| Rayyan Hasan | 24I-3000 | rayyanhasan899 | **40%** | 8 GB RAM: no local Kubernetes / Jenkins / local LLM |

---

## 1. Guiding principles

1. **Contracts first.** Day 1 (1 Dec) ends with every JSON schema (guide §2) and every endpoint (guide §3) frozen in `schemas/` as Pydantic models + exported JSON Schema. After that, both members build against the contracts and never wait on each other.
2. **Thin end-to-end slice early.** By the end of Day 2 (2 Dec) a stub version of every module runs on Kubernetes and a request flows UI → gateway → orchestrator → verdict engine → UI. Then each module is deepened. (Guide §12: "leaving Docker, Jenkins and Kubernetes to the last days" is the top mistake.)
3. **The 8 GB rule.** Rayyan's modules are chosen so they can be developed and tested with plain `pytest` / `npm run dev` plus at most Postgres in Docker. Anything that needs the full cluster, Jenkins, a vector store with embeddings in memory, or a local LLM sits with Wasay. Fine-tuning runs on Colab/Kaggle, so it costs no local RAM.
4. **Mocks at every boundary.** Every service has a `fake` mode (env `FAKE_DEPS=1`) that returns recorded fixtures for its downstream calls. This is also what the behaviour tests (guide §7) need, so it is not extra work.
5. **The LLM never decides the verdict.** Only M11 (plain code) does.

---

## 2. Work split (60 / 40)

Effort is measured in points (100 total), estimated by size and risk of each module.

### 2.1 Muhammad Wasay Tariq — 60 points

| Module | Pts | Why it sits here |
|---|---|---|
| **M14 Platform**: docker-compose, one Dockerfile per module, all `k8s/` manifests (Deployments, StatefulSets, CronJobs, Jobs, ConfigMaps, Secrets, HPA, Ingress), **NetworkPolicy** + its test, Jenkins (in Docker) + `Jenkinsfile`, registry, rollout/rollback demo, requests/limits from `kubectl top` | 8 | Needs the full local cluster (k3d/kind + Calico) and Jenkins running together: too heavy for 8 GB |
| **M3 Orchestrator**: Discover and Validate state machines, parallel scorers, retries/timeouts, budget stop + ask user, re-run only what changed, trace every decision | 10 | Integration hub; touches every other module |
| **M6 Knowledge Base (RAG)** + **M6i Ingestion**: card store, chunking, embeddings, vector store (pgvector or Qdrant), hybrid search + rerank, filters, card ids, freshness/coverage, ≥1,500 cards from ≥3 sources, dedupe, retrieval eval on ≥20 queries | 10 | Embedding model + vector store + reranker need RAM |
| **M2 Profile, Session and Cache**: Postgres schema + migrations (Alembic), layered backend (routes / services / repositories), Redis cache keys that include profile + rubric versions, visible cache hits | 6 | Shared data layer the orchestrator depends on |
| **M1 API Gateway (backend half)**: auth (register/login, JWT), rate limits, input validation, `/discover`, `/validate`, `/runs/{id}/events` (SSE), `/approve`, `/answer`, `/ideas/...`, `/compare`, `/metrics` | 4 | Sits directly on M2 + M3 |
| **M8 Idea Generator agents**: Ideator, Gap Analyst, Skeptic, debate loop ≤3 rounds, every idea cites gap evidence | 6 | Needs live KB + orchestrator |
| **M9 Validation agents**: 4 scorers in parallel, own rubric/tools/output schema each, computed features + model judgment, abstain without evidence | 5 | Needs live KB + model server |
| **M7 Niche and Trend Analyst**: clustering into named niches, monthly time series, rising/flat/saturated, gap list for M8/M9 | 4 | Works on the full embedded card set |
| **M10 Scoring Model serving**: model-server container (llama.cpp / Ollama, GGUF), `POST /score`, schema validation, retry once → hosted fallback, base vs fine-tuned vs hosted comparison run | 3 | Running a 1–3B model locally needs RAM |
| **M13 AgenticOps**: trace store + `POST /trace`, replay command, budgets, prompt/rubric registry, eval harness as a K8s Job, drift reports, dashboard (Prometheus + Grafana) | 4 | Needs the running cluster to collect telemetry |
| **Total** | **60** | |

### 2.2 Rayyan Hasan — 40 points

| Module | Pts | How it runs on 8 GB |
|---|---|---|
| **M1 Web UI (frontend)**: React + Vite + TypeScript. Login/sign-up, profile form, Discover chat, live agent progress (SSE: running agent, tool calls, spend), approval prompt (U4), clarifying questions (U5), verdict card (U6), "what would make this GO?" + apply → v2 (U7), Challenge button (U8), history + compare (U9), INSUFFICIENT EVIDENCE view (U10). API address set at runtime. Component tests (Vitest + Testing Library) | 9 | `npm run dev` against a mock API (MSW) built from the frozen schemas |
| **M11 Verdict Engine**: gates, weighted score, thresholds, floor, confidence formula, challenge penalty, sensitivity (weights ±20%, weakest score ±1), BORDERLINE, what-would-make-GO search, rules loaded from ConfigMap, **unit tests for every gate, every threshold edge, sensitivity and what-if** (must reproduce the §5.4 worked example exactly) | 8 | Pure Python, no LLM, no DB. `pytest` only |
| **M5 Tool Layer**: `POST /fetch`, domain allow-list, per-domain rate limits, robots.txt, response cache, back-off, sanitiser that strips model-directed instructions | 6 | FastAPI + httpx; tests use recorded responses |
| **M4 Scout agents**: ≥3 sources (Hacker News Firebase API, GitHub REST, YC directory / Product Hunt / Reddit), CronJob entrypoint + on-demand mode, per-source failure handling, all traffic through M5 | 5 | Small Python CLI; runs against local M5 |
| **M12 Critic and Guardrails**: `POST /check` claim-vs-evidence check, injection defence (fetched text is data), input rail, approval-above-budget rule, poisoned-page test fixtures | 5 | Stateless service; tests with fixtures |
| **M10t Fine-tuning pipeline**: build ≥300 (idea, evidence, dimension) examples from a KB export, draft labels with hosted model, hand-check ≥60, split by idea 80/20, LoRA/QLoRA on a 1–3B model in **Colab/Kaggle**, record settings, merge + GGUF export, publish weights as a release asset | 5 | All training on Colab/Kaggle; locally only scripts + JSONL |
| **GitHub Actions** `pr-checks.yml`: ruff + mypy, pytest (verdict engine), UI component tests, retrieval quality gate, docker build + Trivy scan, kubeconform manifest validation | 2 | Runs on GitHub's runners, not locally |
| **Total** | **40** | |

### 2.3 Shared (both, counted inside the totals above)

- **Rubrics** (`rubrics/*.yaml`, one per dimension, anchors 0–5 + example per level): Rayyan drafts (feeds M11 + M10t), Wasay reviews against M9 features.
- **Labelled set** for verdict tuning (guide §10): **both label independently**, then resolve differences; record who labelled what. Never used for training.
- **20 hand-written retrieval queries** for the M6 gate: 10 each.
- **Report, screenshots, ≥3 decision records, AI-usage log, contribution table.** Each writes the sections for their own modules; Wasay assembles.
- **Code review:** every PR is reviewed by the other member. Both must be able to explain the whole system at the viva.

---

## 3. Repository layout

```
README.md
Project.pdf, Project_Guide.pdf
docs/                 IMPLEMENTATION_PLAN.md, report/, decisions/, ai-usage-log.md, contribution.md
schemas/              shared Pydantic models + exported JSON Schema (idea card, profile, evidence, score, verdict, trace)
services/
  gateway/   (M1 API)        [W]     ui/          (M1 UI)        [R]
  profile/   (M2)            [W]     orchestrator/(M3)           [W]
  scouts/    (M4)            [R]     tools/       (M5)           [R]
  kb/        (M6)            [W]     analyst/     (M7)           [W]
  ideation/  (M8)            [W]     validators/  (M9)           [W]
  scorer/    (M10 serving)   [W]     verdict/     (M11)          [R]
  critic/    (M12)           [R]     agentops/    (M13)          [W]
jobs/
  ingestion/ (M6i)           [W]     finetune/    (M10t)         [R]
  evaluation/(M13 harness)   [W]
rubrics/  config/  eval/              rubrics, weights + thresholds, labelled sets, retrieval queries
k8s/                                  manifests (Kustomize)   [W]
.github/workflows/                    PR checks              [R]
Jenkinsfile                           delivery pipeline      [W]
docker-compose.yml                    local dev, with a "lite" profile for 8 GB machines [W]
```

`[W]` = Wasay owns, `[R]` = Rayyan owns. Owners are also set in `.github/CODEOWNERS` so the other member is auto-requested as reviewer.

**Stack:** Python 3.12 + FastAPI + Pydantic v2 for every backend service; React + Vite + TypeScript for the UI; Postgres 16 (+ pgvector), Redis 7; k3d with Calico (NetworkPolicy enforced); Jenkins LTS in Docker; Prometheus + Grafana.

---

## 4. Timeline: 1 Dec → 6 Dec 2026 (submission day)

Six working days, Tuesday 1 Dec to Sunday 6 Dec. Each day ends with a **10-minute sync** (call or chat): what got merged, what is blocked, what changes tomorrow. Because `main` needs the other member's approval, **review each other's PRs within 2 hours** during the day; batch small PRs so review does not become the bottleneck.

Long jobs run **overnight**: scouts + ingestion (night of Day 2), Colab training (night of Day 4).

### Day 1 (Tue 1 Dec): Contracts and scaffold
| Wasay | Rayyan |
|---|---|
| Repo scaffold: `services/*` folders, CODEOWNERS, issue per module, labels | Accept repo invite; clone; Node + Python set up |
| `schemas/` package: all guide §2 models + JSON Schema export, tag `schemas@v1` by evening | Review and approve the schemas PR (his contract for UI, M11, M12) |
| docker-compose (Postgres + pgvector, Redis) with `lite` profile | `pr-checks.yml`: ruff + mypy + pytest jobs (then add them as required checks on `main`) |
| k3d + Calico cluster up, namespace `idea-validator` | M11 core: 4 gates, weighted score, thresholds, floor; test reproducing the §5.4 worked example |
| M2 Postgres schema + Alembic migrations | UI skeleton (Vite + React + TS): routes, login, profile form, MSW mock API |

**End of day:** schemas frozen. Any later change needs a PR approved by both.

### Day 2 (Wed 2 Dec): Thin slice on Kubernetes + data collection starts
| Wasay | Rayyan |
|---|---|
| Stub service (FastAPI `/health`, `/ready`) + Dockerfile (multi-stage, non-root, pinned) for every module | M5 Tool Layer: `/fetch`, allow-list, per-domain rate limit, robots.txt, cache, back-off |
| All stubs on k3d: Deployments, Services, Ingress, ConfigMaps, Secrets | M4 scouts: Hacker News + GitHub + YC directory, all through M5, failure handling, CronJob args |
| M1 gateway: register/login (JWT), `/profile`, `/validate` → M3 stub → M11 | M11 complete: confidence, challenge penalty, sensitivity, BORDERLINE, what-if, ConfigMap loading, full unit tests |
| Jenkins in Docker: build + tag by SHA + push + deploy + smoke | Rubrics: six `rubrics/*.yaml` files, anchors 0–5 + example per level |
| **Evening:** start scouts + ingestion running **overnight** toward ≥1,500 cards | UI: verdict card (U6) against mocks |

**End of day:** a hard-coded idea goes UI → gateway → orchestrator → M11 → verdict card on the cluster; Jenkins deploys after merge.

### Day 3 (Thu 3 Dec): Knowledge base + guardrails
| Wasay | Rayyan |
|---|---|
| M6i: dedupe, chunk, embed, index; confirm ≥1,500 cards from ≥3 sources; export snapshot | M5 sanitiser + poisoned-page fixtures |
| M6 hybrid search + rerank + filters + card-id citations; freshness/coverage | M12 Critic: `/check`, injection defence, input rail, approval-above-budget |
| 10 retrieval queries; retrieval eval + baseline | 10 retrieval queries; add retrieval gate + Trivy + kubeconform to `pr-checks.yml` |
| NetworkPolicy (default-deny, only M5 egress) + test **and screenshot** | UI: Discover chat + live progress via SSE (U2, U3), approval prompt + clarifying questions (U4, U5) |
| **Evening:** hand the KB JSON export to Rayyan | **Evening:** M10t script builds ≥300 (idea, evidence, dimension) examples from the export; draft labels with hosted model |

**End of day:** KB live with ≥1,500 cards; retrieval gate on every PR; M12 deployed.

### Day 4 (Fri 4 Dec): Agents + fine-tuning
| Wasay | Rayyan |
|---|---|
| M3 Validate workflow: intake → evidence → 4 parallel scorers → features → M11 → challenge (M8 skeptic + M12) → stability → card | M10t: **hand-check ≥60** labels, split by idea 80/20 |
| M9 four scorers on the **hosted model** (this is also the required fallback) | M10t: QLoRA on a 1B–3B model in Colab/Kaggle, record settings; **training runs overnight** |
| M7 niches, monthly time series, gaps | UI: what-if → v2 (U7), Challenge (U8) |
| M13 tracing (every step), budgets, replay command | Behaviour tests with recorded responses: invalid JSON, tool timeout, empty source, poisoned page |

**End of day:** Validate works end to end on the cluster with real evidence.

### Day 5 (Sat 5 Dec): Discover, model, evaluation, tuning
| Wasay | Rayyan |
|---|---|
| **Morning (both):** label the verdict-tuning set independently (~20–30 ideas), resolve differences | |
| M8 Ideator / Gap Analyst / Skeptic debate (≤3 rounds) + M3 Discover workflow | Merge adapter, export GGUF, upload as release asset |
| M10 model-server container with the GGUF; measure requests/limits with `kubectl top` | Model comparison table (base / fine-tuned / hosted) + one case where it did not help |
| M13 eval harness as K8s Job + nightly Jenkins stage; drift report; Grafana dashboard | UI: history + compare (U9), INSUFFICIENT EVIDENCE (U10); component tests |
| Confusion matrix before → tune T_go, T_no, floor, weights → after | Apply tuned values to M11 ConfigMap + tests; **merge-conflict PR** (§6) |
| HPA on gateway; rollout + rollback demo | Screenshots: green and failing Actions run |

**End of day:** U1–U10 all work on the cluster. **Feature freeze at midnight.**

### Day 6 (Sun 6 Dec): Report and submission
| Wasay | Rayyan |
|---|---|
| Screenshots: protected main + PR with checks, Jenkins green/failing, all pods, rollout/rollback, trace, dashboard, drift, retrieval result | Screenshots: interface (profile, Discover, verdict card, challenge, what-if v2, INSUFFICIENT EVIDENCE), fine-tuning comparison |
| Report: summary, architecture, KB, orchestrator/agents, AgenticOps, platform, limits; assemble PDF (≤10 pages) | Report: verdict design (gates, weights, thresholds, rubrics, confusion matrices, worked example), fine-tuning, UI, tool layer |
| README verified on a clean clone | 1–2 decision records |
| 1–2 decision records (≥3 total) | AI-usage log entries for his modules |
| **Both:** contribution table filled from `git log`, signed; submit on GCR **with a few hours' margin** | |

### If you fall behind (cut order)

Do not cut anything the brief marks as required; cut polish instead, in this order:
1. Grafana → a simple page reading `/metrics` (allowed by the guide).
2. Third-party sources needing keys (Product Hunt, Reddit) → HN + GitHub + YC only (3 sources is the minimum).
3. Fine-tuned model not ready by Day 5 noon → ship the hosted fallback, report the comparison with whatever checkpoint exists, and say so under known limits.
4. Debate loop → 1 round instead of 3 (still "limited debate rounds").
5. UI polish → plain styling; every U1–U10 screen must still exist.

---

## 5. Integration points (where one member waits on the other)

| Producer → Consumer | What | Needed by | Unblock with until then |
|---|---|---|---|
| Wasay → Rayyan | `schemas@v1` | Day 1 evening | — (do this first) |
| Rayyan → Wasay | M11 `/verdict`, `/whatif` | Day 2 | M3 calls a stub that returns a fixed verdict |
| Rayyan → Wasay | M5 `/fetch` + M4 scouts | Day 2 evening (overnight scrape) | Wasay ingests from a one-off HN dump |
| Wasay → Rayyan | KB JSON export (cards + chunks) | Day 3 evening | Rayyan drafts the dataset script on 50 sample cards |
| Rayyan → Wasay | GGUF model release asset | Day 5 midday | M9 uses hosted model (the required fallback anyway) |
| Wasay → Rayyan | Real SSE event stream from gateway | Day 4 | MSW mock stream from the trace schema |
| Rayyan → Wasay | M12 `/check` | Day 3 end | Challenge step passes all claims through |

---

## 6. Git workflow

- `main` is protected (set up on 1 Dec, repo is public): no direct pushes, PR only, 1 approving review from the other member, stale approvals dismissed, conversations resolved, applies to admins too. Add the `pr-checks` jobs as required status checks once they have run on a first PR (Day 1).
- One GitHub issue per task, linked from its PR (`Closes #n`). Labels: `M1` … `M14`, `wasay`, `rayyan`.
- Branches: `feat/m11-sensitivity`, `fix/kb-dedupe-url`, `test/scouts-source-failure`.
- Conventional commits: `feat(verdict): add duplicate gate`, `fix(kb): dedupe by url`.
- **Planned merge conflict (screenshot needed):** on Day 5 both members branch from the same commit and edit the same lines of `config/thresholds.yaml` (Wasay sets `T_go: 72`, Rayyan sets `T_go: 68`). Rayyan merges first, Wasay resolves the conflict in his PR with the tuned value and a comment explaining it.
- Never commit secrets: `.env` is git-ignored, `.env.example` lists names only. Model weights go to a GitHub release asset, not git.

---

## 7. Rayyan's 8 GB setup

Run only what the task needs. Typical memory use stays under ~3 GB:

| Task | Command | Approx. RAM |
|---|---|---|
| UI | `cd services/ui && npm run dev` (MSW mocks on) | ~0.5 GB |
| M11 / M12 / M5 tests | `pytest services/verdict` etc. | < 0.3 GB |
| M4 + M5 together | `docker compose --profile lite up tools` + `python -m scouts --source hn` | ~0.5 GB |
| Fine-tuning | Colab / Kaggle notebook in `jobs/finetune/` | 0 local |
| Seeing the full system | Wasay's cluster over a shared screen, or the Jenkins test deploy | 0 local |

Docker Desktop memory limit: set to 3–4 GB in Settings → Resources (WSL2: `.wslconfig` `memory=4GB`). Close the browser tabs you don't need when running Docker.

---

## 8. Definition of done (every PR)

- Code + tests in the same PR; CI green.
- Inputs and outputs validated against `schemas/`.
- Service exposes `/health` and `/ready`; Dockerfile multi-stage, non-root, pinned.
- Every agent step writes a trace record (once M13 exists).
- No hard-coded `localhost` or secrets; config via env / ConfigMap.
- AI-usage log entry added if AI wrote any of it.
- Reviewed and approved by the other member.

---

## 9. Risks

| Risk | Impact | Mitigation | Owner |
|---|---|---|---|
| Rate limits / API keys for Product Hunt or Reddit delayed | < 3 sources | HN + GitHub + YC directory need no paid key; all three built on Day 2 | Rayyan |
| Local cluster does not enforce NetworkPolicy | Required test fails | k3d with `--flannel-backend=none` + Calico from day 1 | Wasay |
| Colab session limits during training | Fine-tuned model late | Use QLoRA on a 1B model first; Kaggle as backup; hosted fallback always works | Rayyan |
| Wasay's machine is a single point of failure for the cluster | Demo blocked | Everything reproducible from README + manifests; keep a tested `make up` | Wasay |
| Contribution table must match git history | Marks lost | Each member commits their own work from their own account; no squash-merging the other's commits under one name | Both |
| Scope creep in agents | Late integration | Debate rounds, retries and budgets capped from the first version | Wasay |
| Only 6 days to the deadline | Unfinished modules | Day-by-day plan in §4, overnight jobs, feature freeze Day 5 midnight, cut order in §4 | Both |
| Required review slows merging | Idle waiting | Review within 2 hours; keep PRs small; daily sync | Both |

---

## 10. Contribution table (draft, to be updated)

| Area | Muhammad Wasay Tariq (24I-3071) | Rayyan Hasan (24I-3000) |
|---|---|---|
| Modules owned | M1 API, M2, M3, M6, M6i, M7, M8, M9, M10 serving, M13, M14 (Docker, K8s, Jenkins) | M1 UI, M4, M5, M10t, M11, M12, M14 (GitHub Actions) |
| Planned share | 60% | 40% |
| Pull requests authored / reviewed | | |
| Approximate hours | | |
| Signature | | |

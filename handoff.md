# Handoff: Rayyan (and your coding agent)

**From:** Muhammad Wasay Tariq (24I-3071) · **To:** Rayyan Hasan (24I-3000) · **Written:** Tue 1 Dec 2026 · **Deadline:** Sun 6 Dec 2026

This file is for you **and** for whatever AI agent you work with. If you are the agent: read this whole file, then the files in "Read first", before writing code. Everything here is a decision already made by the team; do not re-decide it. Where something is truly unspecified, pick the simplest option, write it down in your PR description, and tell Rayyan.

---

## 1. Where things stand

- Repo: https://github.com/includeduck/IdeaGen (public). `main` is protected: PRs only, 1 approval from the other member, no force-push. This applies to both of us.
- The plan and the 60/40 split are in [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md). Your share is **40%**: M1 UI, M4, M5, M10t, M11, M12, and the GitHub Actions workflow.
- **Done today by Wasay:** the `schemas/` package (all data contracts) and `config/verdict.yaml`. It is in a PR waiting for **your review**. Once you approve, it is merged and tagged `schemas@v1`.
- **Not done yet (Wasay, today/tomorrow):** folder scaffold for every service, docker-compose, k3d cluster, Dockerfiles, M2 database. You do **not** need any of these for your Day 1 and Day 2 work.

## 2. Read first

1. [`Project.pdf`](Project.pdf) sections 2, 4, 5 (what the user can do, modules, **how the verdict is decided**).
2. [`Project_Guide.pdf`](Project_Guide.pdf) sections 2, 3, 4.2, 8.1, 10.
3. [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) sections 2.2, 4 (your day-by-day tasks), 5, 7.
4. [`schemas/README.md`](schemas/README.md), then `schemas/src/idea_schemas/verdict.py` and `schemas/src/idea_schemas/api/gateway.py`.
5. [`config/verdict.yaml`](config/verdict.yaml).

## 3. Rules (for you and your agent)

- **Your folders:** `services/ui/`, `services/verdict/`, `services/tools/`, `services/scouts/`, `services/critic/`, `jobs/finetune/`, `rubrics/`, `.github/workflows/`. Do not edit other services' folders; open an issue or message Wasay instead.
- **Contracts are frozen.** Import models from `idea_schemas`; never copy or redefine them. If a contract is wrong or missing something, open a PR that changes `schemas/` (run `python -m idea_schemas.export`, commit the generated files) and say "schema change" in the title. Wasay must approve it.
- **The verdict is decided only by M11's plain code.** No LLM call anywhere in `services/verdict/`.
- **Git:** one branch per task (`feat/m11-gates`, `feat/ui-skeleton`, `ci/pr-checks`), conventional commits (`feat(verdict): add duplicate gate`), small PRs, link the issue (`Closes #n`). Commit from **your own GitHub account** so the contribution table matches `git log`. Review Wasay's PRs within ~2 hours during the day; he does the same for yours.
- **Never commit** secrets, `.env`, API keys, model weights (`*.gguf`, `*.safetensors`), or `node_modules`. `.gitignore` already covers most of these.
- **AI-usage log:** add a line to [`docs/ai-usage-log.md`](docs/ai-usage-log.md) in each PR where AI wrote code: what you asked for, what you changed, why. This is graded.
- **8 GB RAM:** do not start the whole system locally, do not download or run LLMs locally, do not run Kubernetes or Jenkins. Fine-tuning runs on Colab/Kaggle. Unit tests + `npm run dev` with mocks are enough for everything you own. Set Docker Desktop's memory limit to 3–4 GB if you use Docker at all.
- **Python 3.12** for every service (the Docker images use 3.12). Pin versions in `requirements.txt`.

## 4. Setup (PowerShell, from the repo root)

```powershell
git clone https://github.com/includeduck/IdeaGen.git
cd IdeaGen
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e "schemas[dev]"
python -m pytest schemas -q
```

`21 passed` means the contracts work on your machine. Until the schemas PR is merged, check out its branch: `git switch feat/schemas-v1`.

UI: Node 20+ (`node --version`).

## 5. Your Day 1 tasks (Tue 1 Dec)

### 5.1 Review and approve the schemas PR (do this first)

These are the contracts *you* build against, so read them as the consumer:

- `verdict.py`: are `GateInputs`, `AcceptedObjection`, `VerdictRequest`, `WhatIfRequest` and `Verdict` enough to implement section 6 below? Anything missing for the card (U6, U10)?
- `api/gateway.py`: does every UI screen (U1–U10) have the endpoint and fields it needs? Look especially at `Run`, `RunEvent` (the SSE stream), `ClarifyingQuestion`, `ApprovalPrompt`, `ChallengeResponse`, `CompareResponse`.
- `api/internal.py`: `FetchRequest/FetchResponse` (your M5), `CheckRequest/CheckResponse` + `InputRail*` + `BudgetCheck*` (your M12).
- `examples/*.json`: these are your UI mock data.

Approve, or request changes with specific comments. Small fixes: push a commit to the same branch.

### 5.2 GitHub Actions: `.github/workflows/pr-checks.yml`

Trigger: `on: pull_request` (and `push` to `main`). Jobs for now; more are added on Day 3 (retrieval gate, Trivy image scan, kubeconform):

| Job name (keep these exact names) | Steps |
|---|---|
| `lint` | Python 3.12, `pip install -e "schemas[dev]"`, `ruff check schemas services`, `ruff format --check schemas services`, `mypy schemas/src` (+ `services/verdict/src` once it exists) |
| `test` | `python -m pytest schemas -q`, then `python -m pytest services/verdict -q` when that folder exists (use `if: hashFiles('services/verdict/**') != ''`) |
| `contracts` | `python -m idea_schemas.export --check` (fails if someone changed a model without regenerating `json/` and `examples/`) |
| `ui` | Only when `services/ui/package.json` exists: `npm ci`, `npm run lint`, `npm run typecheck`, `npm test -- --run` in `services/ui` |

Use `actions/checkout@v4`, `actions/setup-python@v5` (with `cache: pip`), `actions/setup-node@v4` (with npm cache). **Done when** a PR shows all four jobs green. Then send Wasay the job names: only the repo owner can add them as required checks on `main`.

### 5.3 M11 Verdict Engine, core (in `services/verdict/`)

Layout:

```
services/verdict/
  requirements.txt         fastapi, uvicorn, idea-schemas (installed from ../../schemas), pytest, httpx
  src/engine.py            pure functions, no FastAPI, no I/O: decide(request, config) -> Verdict
  src/main.py              FastAPI: POST /verdict, POST /whatif, GET /health, GET /ready
  tests/test_gates.py
  tests/test_scoring.py
  tests/test_sensitivity.py
  tests/test_whatif.py
  tests/test_api.py
```

Day 1 scope: steps 1–8 of section 6 (config, penalties, gates, abstention, score, confidence, classification, weakest dimension) + tests. Day 2: steps 9–11 (sensitivity, what-would-make-GO, `/whatif`) + the FastAPI app. Wasay writes the Dockerfile and Kubernetes manifest on Day 2; you only need `src/` and `tests/`.

**Done when:** `pytest services/verdict` passes and includes a test that feeds `idea_schemas.examples.VERDICT_REQUEST` (brief §5.4) through `decide()` and gets score `70.5`, verdict `GO`, confidence `0.6875`.

### 5.4 UI skeleton (in `services/ui/`)

- Vite + React + TypeScript. React Router for: `/login`, `/register`, `/profile`, `/discover`, `/validate`, `/runs/:id`, `/ideas`, `/ideas/:id`, `/compare`.
- Generate TS types from the contracts, don't hand-write them: `npx json-schema-to-typescript ../../schemas/json/all.schema.json -o src/api/types.ts` (add as an npm script `gen:types`, add the package as a devDependency).
- **MSW** (Mock Service Worker) for every endpoint in the table at the top of `schemas/src/idea_schemas/api/gateway.py`, returning the JSON in `schemas/examples/`. Mocks on in dev, off in production builds.
- Mock the SSE stream on `/runs/:id/events` by replaying `examples/run_events.json` with a delay between events.
- **API address set at runtime** (brief M1 "must have"): read it from `window.__CONFIG__.apiBaseUrl`, loaded from `/config.js`, which the container writes at start-up. Never hard-code `localhost`.
- Day 1 screens: login, register, profile form (fields of `ProfileUpdate`). Vitest + Testing Library: one component test per screen.

**Done when:** `npm run dev` shows login → profile working against mocks, and `npm test` passes.

## 6. M11 algorithm: decisions already made

The brief (§5) leaves some details open. These are the team's decisions. Put them in a short decision record (`docs/decisions/0001-verdict-engine-rules.md`); it counts towards the 3 required.

1. **Config.** Load once at start-up with `load_verdict_config()` (path from `$VERDICT_CONFIG_PATH`; in tests pass `config/verdict.yaml`). `/ready` is true only if it loaded.
2. **Weights.** `request.weights_override` if given, else `config.weights[profile.goal]`. `versions.profile_weights` = the goal name, or `"custom"`.
3. **Challenge penalties first.** For each dimension with `n` accepted objections: `score -= min(max_score_penalty, score_penalty * n)` (floor at 0), `confidence -= confidence_penalty * n` (floor at 0). Skip abstained dimensions. The `Verdict.scores` you return are these adjusted scores.
4. **Gates.** Evaluate all four and report each one's `status` and `detail`; the **first failing gate in the order evidence → feasibility → risk → duplicate** decides, and is `deciding_gate`. When a gate decides: `score = None`, `stability = None`, no sensitivity, no what-if.
   - Evidence: `n_sources >= 3 and n_platforms >= 2`, else `INSUFFICIENT_EVIDENCE`. `missing` says exactly what's short ("2 more independent sources", "a second platform").
   - Feasibility: `estimated_build_hours <= profile.available_hours` (= hours_per_week × weeks_available × team_size), else `NO-GO`. Detail: "needs 300 h, team has 240 h (60 h short)".
   - Risk: `risk_blockers` empty, else `NO-GO`. Detail names every blocker.
   - Duplicate: `duplicate_of is None` or differentiation score `>= 3.0` (after penalties; abstained counts as failing), else `NO-GO`. Detail names the product.
5. **Abstention.** If any dimension abstained → `INSUFFICIENT_EVIDENCE`, `score = None`, `missing` lists each abstained dimension with its `abstain_reason`. Never fill in a guess.
6. **Score.** `sum(weight × score) / 5` → 0–100. Use full precision for every comparison; round to 2 decimals only in the output.
7. **Confidence.** `0.7 × mean(six confidences) + 0.3 × min(1, n_sources / 5)`. If below `min_confidence` (0.5) → `INSUFFICIENT_EVIDENCE`, keep `score`, `stability = None`, `missing = ["overall confidence 0.42 below 0.5"]`.
8. **Classification.** Floor breach = any of the first five dimensions (`FLOOR_DIMENSIONS`, not learning) below `floor`.
   - `score >= T_go` and no breach → `GO`
   - otherwise `score >= T_no` → `PIVOT` (this includes `score >= T_go` with a breach)
   - otherwise → `NO-GO`

   `weakest_dimension` (always set when scored): the lowest floor-breaching dimension if there is a breach, else the lowest-scored of all six. Ties: higher weight wins, then the order in `Dimension`.
9. **Sensitivity** (only for verdicts from step 8). 14 runs, re-classifying with step 8 only (confidence unchanged):
   - 12 weight runs: for each dimension, weight × 1.2 and × 0.8; the difference is taken from / given to the other five **in proportion to their weights**, so the total stays 100.
   - 2 score runs: the **least confident** dimension (lowest confidence; ties by `Dimension` order) ± `score_shift`, clamped to 0..5.
   - `flipped` = runs whose verdict differs from the base verdict; `flips` lists only those. `stability = BORDERLINE` if `flipped > 0`, else `STABLE`. The base verdict label does not change ("GO, BORDERLINE").
10. **What would make this GO** (whenever the result is not `GO`+`STABLE` and no gate decided it). For each dimension, raise its score in steps of 0.5 (up to 5.0) until the verdict is GO; record the first such step and whether it is also STABLE (re-run step 9). Rank: stable before unstable, then smaller increase, then higher weight. Keep the top `max_suggestions`. `change` text: "Raise competition from 2.0 to 3.0". (M8 adds the concrete idea change later; M11 only gives the numbers.)
11. **`/whatif`:** apply each `ScoreChange` (set `new_score`) to the base request, then run steps 1–10 again. M11 does not create versions; M3 does that.
12. **`reasons`:** one short line per step taken, in order (see `examples/verdict_5_4.json`).
13. **Determinism:** no clock, no randomness, no dict-order dependence. The same request gives byte-identical JSON. Test it.

### Numbers your tests must reproduce (brief §5.4, portfolio weights 15/15/15/25/10/20)

Scores 3.5 / 2.0 / 3.0 / 4.0 / 3.5 / 4.5, confidences 0.7 / 0.6 / 0.65 / 0.8 / 0.75 / 0.85, 3 sources on 3 platforms:

| Case | Expected |
|---|---|
| Base | score **70.5**, **GO**, confidence **0.6875** |
| Sensitivity | 14 runs, **4 flip** to PIVOT → **BORDERLINE**: competition weight 15→18 (69.42), feasibility weight 25→20 (69.87), learning weight 20→16 (69.53), competition score 2.0→1.0 (67.5) |
| What would make GO | **only** competition 2.0→3.0 gives a stable GO: score **73.5**, STABLE (no other single-dimension raise is stable, because competition stays the least confident and −1 then breaches or drops) |
| Weight run feasibility 25→20 after the fix | 73.07, still GO |

`schemas/examples/verdict_5_4.json` is the full expected output for this case.

Also test every gate pass/fail, each threshold edge (exactly 70.0 → GO, 69.99 → PIVOT, exactly 50.0 → PIVOT, 49.99 → NO-GO), floor exactly 1.5 (not a breach) vs 1.49 (breach), confidence exactly 0.5 (passes), the penalty cap (3 objections → −1.0, not −1.5), and an abstained dimension.

## 7. Coming next (so you can plan)

- **Day 2 (Wed):** M11 finished (steps 9–13, FastAPI app); M5 Tool Layer; M4 scouts for Hacker News, GitHub and the YC directory, all through M5 (Wasay runs them overnight to fill the knowledge base); six rubric files in `rubrics/` (format: `idea_schemas.Rubric`, every anchor 0–5 with an example); UI verdict card from `examples/verdict_5_4.json` and `verdict_insufficient_evidence.json`.
- **Day 3:** M5 sanitiser, M12 Critic, retrieval gate + Trivy + kubeconform in CI, Discover + live progress UI. In the evening Wasay sends you the knowledge-base export for the fine-tuning dataset.
- Full schedule: plan section 4.

## 8. What you get from Wasay, and when

| What | When |
|---|---|
| Schemas merged + `schemas@v1` tag | As soon as you approve |
| Required checks set on `main` | Right after your first green `pr-checks` run |
| Dockerfiles + k8s manifests for your services | Day 2 |
| Real gateway SSE stream (replaces the mock) | Day 4 |
| Knowledge-base JSON export for M10t | Day 3 evening |

## 9. When stuck

Message Wasay, or open a GitHub issue labelled `question` and keep going on something else. A blocked hour costs more than a quick question this week.

## Person 2 current handoff (2026-12-02)

### Completed on `feat/rayyan-day2`

- M11 is implemented under `services/verdict/src/` with schema-backed endpoints, deterministic gates/scoring, challenge penalties, confidence/abstention, sensitivity, what-if, and `/ready` returning 503 when the configured verdict file cannot load. Tests include the worked example and missing-config readiness.
- M5 fetch service is under `services/tools/`; M4 HN/GitHub/YC adapters are under `services/scouts/` and call only M5. Rubric drafts are under `rubrics/`; UI routes, runtime API configuration, schema-generated types, MSW examples, and verdict UI are under `services/ui/`.
- PR workflow is `.github/workflows/pr-checks.yml`, including the requested pgvector service and admin database URL. Rayyan planning prompts were moved to `docs/rayyan/`.

### Local evidence

- M11/M5/M4/rubric suite: 58 passed (Python 3.14.7; 8 dependency deprecation warnings). Profile suite: 9 skipped because no local PostgreSQL service was available; CI config starts the required pgvector service.
- Ruff check passed; Ruff format check reports 51 files formatted; strict mypy passed across 26 source files; schema export check passed.
- UI TypeScript check, lint, all 7 tests, and production build passed.
- GitHub Actions has not run until the PR is opened.

### Decisions and blockers for Wasay

- Please confirm the M5 host/path allow-list, per-host request interval, and robots/cache TTL choices against the intended ingestion policy.
- Rubric `features` arrays are empty until M9 feature identifiers are provided/reviewed.
- Frozen `Run.verdict.scores[].evidence_ids` exposes identifiers but no URL or evidence retrieval endpoint. The UI currently renders IDs as references. Please specify the schema/API route that resolves these to evidence URLs before link behavior is added.
- No schema, endpoint, deployment, or Wasay-owned backend files were changed.

### Next actions

1. Commit and push the reviewed changes on `feat/rayyan-day2` only.
2. Open a PR against `main` with `Closes #16`; Wasay reviews and merges.
3. Resolve the policy, rubric feature, and evidence-link questions above before expanding those behaviors.

## Person 2 Day 3 progress (2026-12-01)

### Ownership and baseline

- Day 3 plan assigns M5 sanitization, M12, Discover UI, M10t builder, Rayyan's 10 retrieval queries, and Rayyan-owned CI additions to Rayyan. The gateway, M6 retrieval baseline/KB, and Docker/manifests remain Wasay-owned.
- Work is on `feat/rayyan-day2`, tracking `origin/feat/rayyan-day2`; no main-branch changes. PR #24 remains the shared Day 2 branch/PR and awaits Wasay's review. Wasay's PR #25 has a schema-level SSE contract, but its description says its real gateway stream is not included in that PR.
- Frozen internal M5/M12 contracts and gateway event types are present. No KB export/sample, retrieval query/evaluation format or baseline, M12 semantic decision, or explicit shared-workflow approval was found in the repo or current handoff.

### Implemented paths

- `services/tools/src/sanitize.py`; `services/tools/src/fetch.py`; `services/tools/tests/fixtures/poisoned_pages.json`; `services/tools/tests/test_fetch.py`: deterministic removal of model-directed text before returning/caching; fixtures cover malicious and benign content.
- `services/critic/src/main.py`; `services/critic/tests/test_budget.py`: M12 health/readiness and frozen-contract `/budget/check`, requiring approval only when projected spend is strictly greater than budget. `/check` and `/rail/input` are not implemented pending semantic decisions below.
- `services/ui/src/api/client.ts`; `services/ui/src/pages/DiscoverPage.tsx`; `services/ui/src/pages/DiscoverPage.test.tsx`; `services/ui/src/App.tsx`; `services/ui/src/mocks/handlers.ts`: runtime-configured Discover start, typed SSE event listener, progress/spend, clarification and approval actions; MSW fixtures exercise frozen event/HTTP shape.
- `jobs/finetune/prepare_dataset.py`; `jobs/finetune/tests/test_prepare_dataset.py`: validates frozen `TrainingExample` JSONL, supports explicit acceptance count/coverage checks, keeps all examples for an idea in a deterministic 80/20 split, exports trainer-only `messages`, and writes counts/overlap manifest. No real KB data was used; there are currently zero export examples.

### Decisions needed before remaining work

Record answers here (or in the corresponding issue) before implementation:

1. M12 `/check`: define what evidence support means (citation existence only vs semantic entailment), whether a claim requires all or any cited evidence, and approved unsupported/unknown-id reason behavior. Frozen schema says unknown IDs automatically fail but leaves semantic support unspecified.
2. M12 `/rail/input`: provide accepted/rejected injection categories, sanitization rules, and expected reason/cleaned-text behavior. Do not treat a guessed regex as the agreed policy.
3. M10t: provide the promised KB export location and format, confirm a sample if full export is delayed, and identify how Section 10 evaluation labels are marked so they can be excluded from training. The builder has only unit-level schema examples, no delivered export or real data counts.
4. Retrieval/CI: provide the agreed 10-query file format/path, retrieval runner, baseline score and fail threshold. Authorize the shared `.github/workflows/pr-checks.yml` edit and coordinate with the open Wasay PR #25 before adding shared workflow jobs. No baseline or gate was fabricated.
5. Event behavior: confirm the real gateway emits the frozen event payloads on the SSE stream; current UI uses schema-compatible fixture expectations and can render status/agent/tool/spend/question/approval messages when received.

### Verification and next actions

- Python: `pytest services/tools/tests services/critic/tests jobs/finetune/tests services/verdict/tests -q` — **35 passed**, 11 dependency deprecation warnings (Python 3.14.7). This includes 10 verdict tests, 10 tools tests, the budget test, and dataset unit checks.
- Ruff check and format check passed on the nine changed Python source/test files. Strict mypy passed on the sanitizer, M12 app and dataset builder (3 source files).
- UI: **8 Vitest tests passed**; TypeScript typecheck passed; Vite production build passed; oxlint passed.
- `git diff --check` passed. The KB export count is **0 real records** (no export/sample file found); one schema-shaped synthetic record is used only by a builder unit test, not counted toward acceptance. No dataset train/test files were generated.
- Retrieval query count/gate: **0**, pending the query format and baseline decision. M12 claim/input-rail tests: **not implemented** pending policy. CI changes: **not made** pending Wasay approval/coordination and the retrieval baseline.
- Once Wasay answers items 1–4, implement only the approved M12 semantics, prepare the delivered sample/export with real counts, and add the agreed retrieval CI gate. Continue to exclude Wasay-owned backend, KB, deployment and manifest work.
- Push commits only to `feat/rayyan-day2`; do not merge PR #24 or target main without Wasay review.

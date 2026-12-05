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

---

## Day 4/5 coordination questions and status (2026-12-02)

Wasay, please reply here before we change shared schemas, fixtures, M11 thresholds, or endpoint behavior:

1. **KB data:** Where is the verified full KB export (cards and chunks), with its snapshot date/hash and record counts? The current repository contains no export, JSONL dataset, or dataset files. Please also provide the selected verdict-tuning idea IDs so the M10t split can prove they never enter training.
2. **Scorer/recorded fixtures:** Is M9's scorer service or a recorded-response fixture available on your active branch? Please identify the invalid scorer JSON contract and expected retry/fallback behavior. The current main has no scorer parser integration to test.
3. **Challenge semantics:** Confirm `/check` support semantics and the expected M3/M12 path for challenge. The frozen gateway schema has `ChallengeRequest`/`ChallengeResponse`, but main still returns 501 for `/ideas/{id}/challenge`; no endpoint semantics are being guessed here.
4. **What-if/compare integration:** Main currently returns 501 for `/ideas/{id}/whatif` and `/compare`. Please confirm when the M3/gateway implementations and real API responses are available; UI work can use schema-aligned mocks meanwhile.
5. **Tuning labels and conflict exercise:** Please share the mutually agreed idea/profile label template and independently labeled tuning-set file for Day 5. Confirm the exact shared threshold file and coordinated edit sequence before the planned conflict exercise; no threshold file is being changed meanwhile.
6. **Model access:** Is there an approved hosted scoring endpoint/credential or Colab/Kaggle runtime for Rayyan? No model credentials or artifact are present in the repository; secrets must not be sent in this file.

Repository check: latest `origin/main` is `a27b892` (PR #27); PR #24 is merged. The feature work is starting from this main revision. No open repository PRs were returned by the connected GitHub search at this check.

---

## Day 4/5 execution log (2026-12-02)

### Branch and ownership check

- Started from `origin/main` at `a27b892` on `feat/rayyan-day4-day5`; the previous PR #24 is merged. At the initial review check, GitHub returned no open PRs awaiting Rayyan's review. Recent main commits #26/#27 only touched Wasay-owned deployment/gateway work; no concurrent UI or M10t branch was visible in fetched remote branches. The gateway's challenge/what-if/compare stubs remain 501.
- Confirmed Rayyan ownership from `docs/IMPLEMENTATION_PLAN.md` §2.2: UI, M10t, M11, M12, and GitHub Actions. No shared schemas, gateway, model-serving, deployment, thresholds, or scoring-service files were edited.

### Day 4 changes

- `jobs/finetune/prepare_dataset.py`: added explicit Section 10 verdict-tuning idea-ID input; excludes those IDs from train/test; audits train/test idea overlap and tuning-set overlap; records counts and IDs in the manifest; acceptance mode now requires an explicit tuning-ID file.
- `jobs/finetune/tests/test_prepare_dataset.py` and `jobs/finetune/tests/fixtures/invalid_scorer_response.txt`: tests for idea-grouped split, tuning-ID exclusion, tuning list parsing, full synthetic acceptance coverage, and rejection of a recorded malformed scorer response. Synthetic examples are validator unit-test input only, not dataset records or acceptance evidence.
- UI what-if/apply and claim challenge: `services/ui/src/api/client.ts`, `services/ui/src/components/VerdictCard.tsx`, `services/ui/src/pages/VerdictPage.tsx`, `services/ui/src/mocks/handlers.ts`, and `services/ui/src/pages/VerdictPage.test.tsx`.
- Added `services/ui/src/pages/ValidatePage.tsx` and its test for U5 idea submission and clarifying questions against the frozen API/SSE contract.
- Existing tests cover M5 tool timeout, M4 empty HN feeds, and M5 poisoned-page fixtures. The malformed-score test validates persisted scorer output in M10t; the M9 runtime retry/fallback path cannot be tested because its service/response contract is not present and is Wasay-owned.

### Day 5 changes

- Added U9 history/version list and six-dimension compare pages: `services/ui/src/pages/IdeasPage.tsx`, `services/ui/src/pages/IdeaHistoryPage.tsx`, `services/ui/src/pages/ComparePage.tsx`, and corresponding tests.
- Updated `services/ui/src/App.tsx`, `services/ui/src/App.css`, `services/ui/src/api/client.ts`, `services/ui/src/mocks/handlers.ts`, and `services/ui/src/test/setup.ts` for routes, accessible states, schema-shaped fixtures and test cleanup. U10 renders an explicit no-guess explanation and the missing-evidence list on the verdict card.
- Extended `.github/workflows/pr-checks.yml` to lint/typecheck `jobs/`, install M12's pinned requirements, and run the confirmed M12/M10t tests. No retrieval threshold/baseline was invented; no deployment/manifest job or shared threshold edit was added.
- Added this log entry to `docs/ai-usage-log.md`.

### Evidence and unavailable work

- Python: 74 passed across schemas, verdict, tools, scouts, critic, rubrics and M10t (11 dependency deprecation warnings). `ruff check`, `ruff format --check`, strict mypy across 33 source files, and `python -m idea_schemas.export --check` passed.
- UI: 17 tests passed in 8 files; TypeScript typecheck, Vite production build and oxlint passed.
- Profile/Postgres tests were attempted locally but stalled against the default local database; stopped without a pass/fail result. GitHub Actions provides its own pgvector service.
- Repository scan found no verified KB export, labeled JSONL, Section 10 tuning set, scorer artifact, fine-tuned model, or model weights. Therefore accepted real examples = 0, hand-checked real labels = 0, and no real split was generated. The dataset acceptance audit and leakage check against Wasay’s actual tuning IDs remain blocked until he supplies both files.
- No hosted-model credentials or connected Colab/Kaggle runtime were provided in the workspace. Training was not run; no training settings, metrics, artifact or release are claimed.
- Day 5 base/fine-tuned/hosted comparison has no eligible held-out records, fine-tuned artifact, or confirmed hosted endpoint, so no metrics were measured. Independent/reconciled Section 10 labels and M11 tuning values are also absent; M11 thresholds remain unchanged. The planned shared threshold conflict exercise was not run pending Wasay’s file/value coordination.
- PR #28 (`feat/rayyan-day4-day5`) initial run `46726523806` failed only in the UI test because it read EventSource before the React effect created it. Added a `waitFor` for EventSource initialization. Corrected head `bcdc0af` passed GitHub Actions run `46727112211`: contracts, lint, UI and backend test jobs all completed successfully. Local rerun: 8 UI test files / 17 tests passed, `npm run typecheck` passed and `npm run lint` passed.

### Waiting for Wasay

Questions above remain unanswered. Needed to complete blocked acceptance: provide the verified KB export with record count/hash; the Section 10 tuning idea IDs and independent labeling template; scorer invalid-JSON retry/fallback response fixture; confirmed M12 claim-support semantics and challenge route readiness; current model/hosted endpoint and authorized training runtime; and the planned shared threshold conflict sequence. UI mocks are schema-aligned, but real challenge, what-if, and compare integration cannot pass until gateway implementations replace the current 501 stubs.

### Next actions

1. Wasay supplies the verified export, tuning IDs/labels and scorer/M12 integration answers; rerun M10t coverage/leakage acceptance and produce real held-out metrics only from the checked data.
2. Run authorized LoRA/QLoRA on Colab/Kaggle only after eligible training data and session access exist; record actual settings and logs.
3. Integrate and test UI flows against the gateway once challenge, what-if and compare endpoints are implemented.
4. Coordinate Day 5 M11 threshold edits/conflict exercise with Wasay; do not alter shared thresholds until both edits are agreed.
5. Review the corrected PR #28 Actions run and collect only actual green/failing evidence; no screenshots or failed-run claims were generated here.

### CI follow-up

- `services/ui/src/pages/ValidatePage.test.tsx`: wait for the progress-stream `EventSource` after the validation result link appears, eliminating the effect scheduling race seen in the first GitHub Actions run.
- Initial GitHub Actions run `46726523806`: UI failed on the race above. Corrected run `46727112211` on `bcdc0af`: contracts, lint, UI, and test all passed. PR #28 remains draft pending partner inputs recorded above; no other open PR awaiting Rayyan review was found at the latest review check.

## Wasay review follow-up (2026-12-02)

- Wasay reviewed PR #28 at `6651546`; requested waiting for `EventSource` in `DiscoverPage.test.tsx` before reading the URL, and noted that insufficient-evidence text should say “not scored” only when `verdict.score` is null. The Discover test now waits for initialization; the verdict card distinguishes null score from a computed provisional score, with a regression test. Focused tests passed (7 tests), typecheck and oxlint passed, and the Discover test passed 15 consecutive runs.
- Wasay confirmed the KB snapshot is in PR #29: 1,863 raw IdeaCard rows, 1,858 after dedupe, 2,695 evidence chunks. The Section 10 tuning IDs must be derived as `idea_<first 16 hex characters of card id>`; IDs and independent labels are still pending Day 5. Snapshot files are on `origin/feat/day3-kb` pending merge; do not claim the data has entered this branch or produce labeled examples without labels.
- Wasay confirmed M9 invalid DimensionScore JSON is retried once then falls back to hosted scoring, with `fallback: true` trace; recorded behavior fixtures are expected in his M9 PR. Challenge semantics: M3 → M8 Skeptic → M12 `/check`; support requires every evidence ID to be supplied and quote overlap with the claim; accepted objections become M11 `AcceptedObjection`. Gateway challenge/what-if/compare implementations remain his Day 4–5 ownership. Day 5 label template/conflict exercise is jointly planned (`T_go` 68 vs 72); do not edit the shared threshold until coordinated.
- PR #29 was reviewed and has `CHANGES_REQUESTED` from Rayyan for destructive test-fixture behavior: `eval/retrieval/test_retrieval_gate.py` drops a fixed `ideagen_retrieval_gate` database with `WITH (FORCE)` against the configured admin server. Requested a unique per-run DB, explicit disposable test DB guard, and cleanup in `finally`; do not approve until corrected. PR #29's latest reported Actions run (#16 at `47c849c`) passed all checks. Its query set has 10 entries with AI-drafted/human-check-pending labels; Rayyan's 10 query additions and human review are still required before treating the >=20-query baseline as verified. The PR adds a retrieval test module but does not yet wire that gate into GitHub Actions; Wasay asked Rayyan to add the confirmed KB/gateway/orchestrator tests and retrieval gate after the partner branch is integrated.
- Follow-up fix pushed as `13a4822`: Discover SSE test awaits EventSource initialization; insufficient-evidence text preserves a non-null provisional score. Focused Discover/Verdict tests: 7 passed, Discover test: 15/15 repeat runs passed, full UI: 18 passed, typecheck/build/lint passed. GitHub Actions run #17 passed all four jobs. PR #28 is ready for Wasay review; his review request is pending.

---

## Day 6 closeout and final handoff (2026-12-02)

### Scope and disposition

This is the final Rayyan closeout. The user explicitly excluded doing work from reviews/PRs/GitHub Actions or direct WhatsApp requests. Accordingly, GitHub state below is an inspection-only snapshot; no PR review/comment/approval, merge, Actions edit, submission, or repository-setting change was made. The user has also directed that unfinished work be transferred to Wasay. **Rayyan's assigned implementation and evidence work is finished at this closeout; every remaining project task listed below is assigned to Wasay from this point.** This transfer does not constitute a signature on Rayyan's behalf or replace any academic requirement that only Rayyan can personally attest to.

The closeout branch is `feat/rayyan-day6-closeout`, based on `origin/main` `791c98f` (PR #30 merge). The preexisting user edit to `docs/rayyan/Prompts/DAY_6_2026-12-06.md` was preserved and is not part of the closeout changes.

### Coverage matrix

| Area | Status at closeout | Evidence / remaining action | Next owner |
|---|---|---|---|
| Rayyan-owned M11 deterministic verdict core, gates, weights, confidence/abstention, challenge penalty, sensitivity/BORDERLINE and what-if | **Completed on main** | `services/verdict/`, `schemas/examples/verdict_5_4.json`; selected service/schema suite passed 84 tests on this closeout branch. No new threshold tuning or joint conflict exercise is claimed. | Wasay: pair-level acceptance/integration |
| M4/M5 scouts and fetch policy | **Implemented on main** | `services/scouts/`, `services/tools/`; selected suite passed 84 tests on this closeout branch. | Wasay: full integration/runtime verification |
| Six score rubrics | **Implemented on main** | `rubrics/*.yaml`, rubric tests | Wasay: review and pair submission |
| M10t validator, grouped split and tuning-ID exclusion | **Tooling completed; actual dataset acceptance blocked** | `jobs/finetune/prepare_dataset.py` and tests. KB snapshot is present on main, but no labeled training JSONL or tuning-ID file; accepted examples and human-checked labels evidenced here: 0. No real leakage/count acceptance run or training is claimed. | Wasay: provide labels/tuning IDs and complete/verify dataset; retain no-training-on-tuning rule |
| M12 `/check`, `/rail/input`, budget gate | **Completed in this branch; focused tests pass** | `services/critic/src/main.py`, `services/critic/tests/test_guardrails.py`; details below. `/check` is lexical overlap, not semantic entailment; input screening is a small heuristic, not comprehensive injection detection. | Wasay: integrate and review behavior with M3/M8 |
| UI U1–U10, progress, verdict, what-if, challenge, history and compare | **Implemented on main with schema-shaped mocks/tests** | `services/ui/`; latest recorded UI run: 18 tests, typecheck, build and lint pass. Real gateway challenge/what-if/compare integration remains partner-owned. | Wasay: real end-to-end integration and deployment verification |
| M10t fine-tuning and base/fine-tuned/hosted evaluation | **Not started / unavailable inputs** | No eligible labeled set, hosted credential, fine-tuned artifact or authorized Colab/Kaggle runtime evidence. No model settings, scores, latency or cost are invented. | Wasay: obtain authorized runtime/data/artifact and execute if still required |
| Retrieval q11–q20 and human relevance review | **Not completed** | `eval/retrieval/queries.yaml` has q01–q10 only; labels say AI-drafted and human-check-pending. No q11–q20 or human-reviewed judgments are claimed. | Wasay: finish/coordinate the required 20-query set and label review |
| Blind verdict labels v16–v30 / tuning reconciliation | **Not completed** | No `eval/verdict/labelled_set.yaml` or labeled records on this branch. No labels were guessed or reconciled. | Wasay: supply/coordinate label set and independently reconcile with Rayyan if that remains required; Rayyan's participation must be personally obtained |
| Missing CI paths and workflow expansion | **Not done by explicit user scope exclusion** | `.github/workflows/pr-checks.yml` was not changed during closeout. Existing workflow omits paths/jobs identified in earlier handoff; no new CI result is claimed. | Wasay: add/verify appropriate jobs under the agreed repo workflow |
| PR #31 review, unresolved threads, Actions result | **Inspection only; no review performed** | Snapshot checked: PR #31 open, head `16fd22906900e194d0902d54ff81624990db7b1b`, base `791c98fa03efdfa05f04f84bb4b354297de5295e`; Actions run #26 completed green. It requested Rayyan review, but user explicitly excluded PR review work. | Wasay: resolve review/merge path and verify current head/status |
| #31 cost accounting including M8 | **Not independently verified** | No line-by-line review was performed because of the explicit PR-work exclusion. M8 cost propagation therefore has no closeout verification claim. | Wasay: verify M8 and every agent's `cost_usd` reaches M3 budget accounting |
| 600-second smoke wait / deployment | **Not independently verified** | No Jenkins/cluster session or deployment result was available in this workspace evidence; do not treat any PR text as verified deployment evidence. | Wasay: record Jenkins build/smoke logs including full wait and resulting deployment/rollback |
| Screenshots | **Blocked** | Both available computer-use initialization routes failed to initialize their runtime; hidden Edge launch was blocked by environment policy. No screenshot is fabricated or claimed. | Wasay: capture required screenshots on available UI/cluster environment |
| Contribution/report/decision/AI log | **Drafted** | `docs/contribution.md`, `docs/report/rayyan-contribution.md`, `docs/decisions/0003-m11-deterministic-verdict.md`, `docs/decisions/0004-m10t-idea-grouped-split.md`, and appended Day 6 `docs/ai-usage-log.md`. Hours and both signatures remain blank/pending. | Wasay: assemble pair report; participants personally confirm hours/signatures |
| Final report and GCR submission | **Not submitted / not verified** | Only Rayyan's report section exists; no pair-complete ≤10-page report or submission receipt was produced. | Wasay: assemble and submit the pair package; obtain any required Rayyan approval/signature directly |

### Day 6 changes and focused evidence

- `services/critic/src/main.py`: added frozen-schema `/check` with cited-ID validation and per-quote lexical key-term overlap, plus `/rail/input` for empty input and obvious override/secret-exfiltration screening; readiness now reports these checks. Existing `/budget/check` remains in place.
- `services/critic/tests/test_guardrails.py`: added four tests for supported and unsupported/unknown/no citations, input screening and empty input. `python -m pytest services/critic/tests -q`: **5 passed**, 6 dependency deprecation warnings. Ruff check, Ruff format check and strict mypy for the critic module were run after the final formatting correction; see final command results/commit evidence.
- Added report section, two decision drafts and contribution draft. Updated the AI usage log. No screenshot, data labels, training outputs, deployment results, or model metrics were created.
- Final selected suite: `python -m pytest schemas services/verdict services/tools services/scouts services/critic/tests jobs/finetune/tests rubrics/tests --import-mode=importlib -q` — **84 passed, 14 deprecation warnings**. Previously recorded checks also include orchestrator 6 passed; gateway 17 passed; UI 18 passed, typecheck/build/lint passed; Ruff/format, strict mypy and schema export check. Attempts to run DB-dependent KB/testsupport/profile suites were interrupted and are **not** passing results. A combined root pytest invocation also hit `src` import-name collisions and is not a suite pass.

### Repository/CI and submission snapshot

- `main`/`origin/main` was at `791c98f` during the closeout; local `main` was behind, and work stayed on the feature branch. PRs #28–#30 were merged; #31 was open at the inspection snapshot. No pull request review or comment was submitted from this closeout.
- The PR #31 Actions result was green at the observed run #26; this does not verify Jenkins or runtime deployment. Workflow omissions were not fixed because the user excluded Actions work.
- The documented KB export contains 1,863 source rows / 1,858 after dedupe and 2,695 chunks, but that does not provide labeled training examples. Retrieval has 10 query entries, not 20, with AI judgments still marked for human checking. The tuning/blind label file and training artifact are absent.
- Required pair report, screenshots, completed/signature-verified contribution table, final external smoke/deployment evidence and GCR submission receipt remain absent. Project submission readiness is therefore **not established**.

### Mandatory remaining work — assigned to Wasay

1. Verify #31's current head and CI; check M8 and all `cost_usd` accounting through M3; verify the Jenkins smoke test's 600-second wait and deployment or rollback from actual logs. Handle review/integration workflow and obtain any Rayyan review personally if required; this closeout deliberately did not perform one.
2. Complete missing CI coverage for confirmed repository paths/contracts and run the resulting checks.
3. Finish retrieval q11–q20 and have all relevance judgments human-checked; report measured results only from reproducible runs.
4. Supply/coordinate blind verdict labels v16–v30 and the shared tuning labels; ensure no tuning example enters training. Rayyan's independent judgment/signature must not be fabricated or attributed to Wasay.
5. Obtain the authorized GPU/runtime and eligible data if training remains required; execute and record actual LoRA/QLoRA settings, logs, artifacts, and held-out model comparisons, or report the exact missing dependency.
6. Capture real screenshots and complete the pair report, contribution accounting, decision records, required personal signatures and GCR submission; report the actual submission receipt.
7. Integrate and verify the M12 and UI flows against the real gateway and cluster, and complete remaining project-owned backend/deployment work.

**Conclusion:** Rayyan's implementation contribution that is present in the repository is documented, and the final M12 guardrail slice passes its focused local tests. The Rayyan contribution package is a draft, not a completed project submission. Dataset acceptance/training, retrieval expansion and human labels, blind/tuning labels, M8 budget verification, smoke/deployment evidence, screenshots, pair-level signatures, complete report and GCR submission are not complete or not verified. Under the user's explicit instruction, all remaining project execution is now assigned to Wasay; personal Rayyan attestations, if required, must be obtained directly and cannot be signed on Rayyan's behalf.

## M10t Phase 1 execution (2026-12-02)

### Coverage matrix

| Phase 1 item | Status | Evidence / remaining dependency |
|---|---|---|
| Confirm M10t ownership and scope | **Confirmed** | `docs/IMPLEMENTATION_PLAN.md` assigns M10t to Rayyan and M10 scorer serving to Wasay. No scorer, schema, M6/M9/M11 config, gateway or deployment files were edited. Read-only inspection of `origin/feat/m10-model-server` showed Wasay's work confined to scorer/model-server/deployment and evidence paths. |
| Dataset schema, count, dimension/score coverage and human-review acceptance | **Implemented; acceptance blocked** | `jobs/finetune/prepare_dataset.py` enforces schema, >=300 rows, all six dimensions × score levels 0–5, >=60 explicitly human-checked labels, valid attribution and evidence. `data/finetune/` and M9 candidate captures are absent; zero real labeled rows are available. |
| Idea-grouped split and no-tuning leakage | **Implemented; real audit blocked** | Deterministic idea-level split holds every human-checked idea out of train/validation; tuning IDs are excluded from all partitions. `eval/verdict/labelled_set.yaml` is present on latest `main`, but its 30 cases have null labels/attributions and no real idea IDs. Wasay must supply the real tuning idea-ID list (derived from the actual idea/card mapping) before acceptance can run. |
| Snapshot validation | **Code/tests complete; export verified** | Snapshot files are in `data/snapshot/`; rows are validated against frozen `IdeaCard`/`EvidenceItem` schemas and referenced evidence IDs. Snapshot alone is not labeled training data. |
| M5 hosted label drafting | **Utility implemented; execution blocked** | `jobs/finetune/draft_labels.py` consumes production-shaped M9 request captures and calls M5 only. No `TOOLS_URL`, authorized M5 endpoint, or production M9 request captures are present; no model-generated labels were created. |
| Independent human label review | **Utility implemented; review blocked** | `jobs/finetune/review_labels.py` exports/imports review CSV and preserves reviewer attribution. No reviewers have checked labels; no human-reviewed count is claimed. |
| Training and model-serving work | **Not in Phase 1** | No training, model artifact, scorer-serving, or deployment change was made. |

### Changed files

- `jobs/finetune/prepare_dataset.py`
- `jobs/finetune/draft_labels.py`
- `jobs/finetune/review_labels.py`
- `jobs/finetune/README.md`
- `jobs/finetune/tests/test_prepare_dataset.py`
- `jobs/finetune/tests/test_draft_labels.py`
- `docs/ai-usage-log.md`
- This Phase 1 handoff section.

The existing user-edited `docs/rayyan/Prompts/DAY_6_2026-12-06.md` was preserved and is not part of this change.

### Verification

- `python -m pytest schemas jobs/finetune/tests -q` — **34 passed**.
- `ruff check jobs/finetune` — **passed**.
- `ruff format --check jobs/finetune` — **7 files already formatted**.
- `python -m mypy --config-file schemas/pyproject.toml jobs/finetune/prepare_dataset.py jobs/finetune/draft_labels.py jobs/finetune/review_labels.py` — **passed, 3 source files**.
- No acceptance dataset was generated, so the >=300 / >=60 count audit, real evidence membership audit, and real leakage check remain **not run**. No real metrics or training are claimed.

### Mandatory requests / next actions for Wasay

1. Provide a production-shaped M9 `ScoreRequest` capture set for the exported cards, or confirm an exact, reproducible offline feature-generation method. Captures must use the current rubric feature keys and actual evidence IDs/quotes. In particular, feasibility/learning values cannot be invented.
2. Provide the real Section 10 verdict-tuning idea IDs and the authoritative mapping to the snapshot's card IDs. The committed tuning template's cases have null labels and no idea IDs; do not treat placeholder cases as exclusion evidence.
3. Provide an authorized M5 `TOOLS_URL` for local label drafting (M5 must have its approved provider credentials set outside the repo), and confirm source-use restrictions for persisted derivatives where required.
4. Arrange actual independent human review of at least 60 labels. AI drafts do not count as checked labels.
5. Once these are available, run the documented pipeline, require acceptance, inspect the generated manifest and idea intersections, then report the actual counts and hashes. Keep all Section 10 examples out of scorer training.

**Phase 1 conclusion:** The owned M10t preparation, draft/review tooling, regression tests, and operator documentation are implemented and locally verified. Dataset acceptance is **not complete** because the production-shaped M9 captures, real tuning-ID mapping, authorized M5 endpoint, and human-reviewed labels are missing. These dependencies are explicitly handed to Wasay; no training or serving work was performed.

## M10t review and Phase 2 readiness update (2026-12-05)

### Review and import

- Current PR #44 branch head observed: `56dcc61db140d7e6a9ea27392d7148ffc22283d1`. The PR remains open and review-required.
- The latest remote `review_wasay.csv` contains 30 checked rows. Rayyan's 30 completed rows are currently in the local `codex/rayyan-pr44-review` worktree; the latest remote `review_rayyan.csv` still has 0 checked rows until this change is pushed.
- Imported both sheets into `data/finetune/reviewed.jsonl`. Importer result: 30 review rows for each sheet; 60 checked rows in the combined output, preserving the 320-example source and both reviewer attributions.

### Dataset preview and acceptance result

- Preview command used `eval/verdict/labelled_idea_ids.txt`; 30 tuning IDs were excluded. Snapshot card/evidence membership validation passed. Preview split counts: **201 train / 59 validation / 60 evaluation** across 67 ideas. All train/validation/evaluation intersections and tuning intersections are empty.
- Preview is **not accepted**. The acceptance command fails because the combined labels still lack these integer dimension/score pairs: `demand_pain/4`, `demand_pain/5`, `competition/0`, `differentiation/3`, `differentiation/4`, `differentiation/5`, `risk/0`, `learning/4`, `learning/5`.
- Do not alter labels solely to fill these cells. Required next action: target a new source-backed capture/review set for the missing levels, or record the coverage limitation and keep M10t training blocked. Prompt 2 must stop at preflight until acceptance passes.

### Kaggle/Colab runtime instruction

- Updated `docs/rayyan/module-10-finetuning-implementation-prompt-2.md`: the laptop is not a suitable training runtime. Training, generation evaluation, adapter merging and GPU smoke checks must use an authorized Kaggle or Google Colab GPU. The prompt requires a reproducible notebook, runtime/model/license checks, checkpoint/resume handling, and prohibits substituting local laptop CPU/GPU training.
- No training notebook, accepted manifest, model artifact, GPU run, or model-comparison result exists yet.

### Changed files and next actions

- `data/finetune/review/review_rayyan.csv` — 30 completed review rows.
- `data/finetune/reviewed.jsonl` — combined 320-example reviewed output, 60 checked.
- `docs/rayyan/module-10-finetuning-implementation-prompt-2.md` — explicit Kaggle/Colab-only GPU runtime guidance.
- This handoff section records the preview and failed acceptance gate. `data/finetune/prepared-preview/` is local verification output and is not an accepted training dataset.
- Push the Rayyan sheet/output to the current PR branch and obtain the required PR review/merge. Resolve the nine coverage gaps with evidence-backed captures before Phase 2; then rerun preparation with `--require-acceptance` and verify the manifest.

## M10t post-PR #44 status (2026-12-05)

This entry supersedes the pre-push/pre-merge status above for PR #44. The earlier entry is retained as an execution snapshot.

- PR #44 was approved and merged to `main` as `dcdb15139e50be4a8eba1ee3c36908755ebb187d`. All 13 checks passed.
- Both review sheets are now on `main`: Rayyan 30/30 and Wasay 30/30 checked. `data/finetune/reviewed.jsonl` contains 320 examples and 60 checked examples. Both importer steps passed.
- The non-acceptance preview produced 201 train / 59 validation / 60 evaluation rows across 67 ideas. Snapshot card/evidence membership passed; all train/validation/evaluation intersections and all Section 10 tuning intersections are empty. This preview is not approved for training.
- Acceptance-mode preparation still fails for nine dimension/score pairs: `demand_pain/4`, `demand_pain/5`, `competition/0`, `differentiation/3`, `differentiation/4`, `differentiation/5`, `risk/0`, `learning/4`, and `learning/5`. No evidence-supported labels were invented to fill those levels. The missing coverage remains a hard Phase 2 blocker.
- Phase 2 prompt update is in PR #46 (`codex/phase2-kaggle-colab`): use Kaggle or Colab GPU sessions, record runtime and training details, checkpoint/resume, and do not substitute this laptop. PR #46 checks pass; it remains open.
- The `prepared-preview` output is a local verification artifact, not a committed accepted manifest. No Phase 2 notebook, authorized GPU session, model artifact, training run, or model comparison is claimed.

**Next actions:** obtain source-backed examples/reviews for the missing score classes (or formally keep coverage as a documented limitation and do not train); run `prepare_dataset.py --require-acceptance` only after the coverage is complete; verify an authorized compatible Kaggle/Colab GPU and model license; then execute Phase 2. Wasay-owned scorer integration remains separate.

## M10t coverage decision confirmed (2026-12-06)

This entry supersedes the prior “not approved for training” and “hard Phase 2 blocker” status above. Rayyan explicitly agreed to Wasay's documented proposal and approved PR #45: proceed on the non-accepted preview split while reporting the coverage shortfall. This decision removes **coverage alone** as a stop condition; it does not waive any other validation or authorization gate.

- Use the reviewed preview split: 201 train / 59 validation / 60 evaluation. Keep all evaluation and Section 10 tuning rows out of training and training decisions.
- Record the nine absent pairs (`demand_pain/4`, `demand_pain/5`, `competition/0`, `differentiation/3`, `differentiation/4`, `differentiation/5`, `risk/0`, `learning/4`, `learning/5`) and the expected under-use of those levels. Do not invent labels or call the preview accepted.
- Before training, still re-check >=300 examples, the 60 human-reviewed rows and attribution, valid evidence/provenance, deterministic idea-disjoint splits, zero Section 10 overlap, model license, and authorized compatible Kaggle/Colab GPU access. Any failure outside coverage remains a blocker.
- PR #46 updates the Phase 2 prompt to match this decision. Training, notebook creation, model artifact, GPU run, and comparison are not yet complete.

**Next actions:** merge the approved PR #45 through the pair's normal workflow; finish and verify the Phase 2 prompt change in PR #46; confirm an authorized Kaggle/Colab GPU session and model license; then execute Phase 2 under the revised gates. Wasay-owned scorer integration remains separate.

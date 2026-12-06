# IdeaGen: Idea Generator with Go / No-Go

CS4032 Software Construction and Development, semester project report

Muhammad Wasay Tariq (24I-3071) · Rayyan Hasan (24I-3000) · repository: https://github.com/includeduck/IdeaGen

Status: final draft, 6 Dec 2026. Sections 3 and 5 were drafted by Wasay from Rayyan's code and
reviewed by him.

## 1. Summary and changes from the given architecture

IdeaGen helps a student choose a project. **Discover** proposes ideas that fill gaps seen in public
evidence and fit the student's profile. **Validate** takes any idea and returns GO, PIVOT, NO-GO or
INSUFFICIENT EVIDENCE, with every score tied to cited evidence. The verdict is computed by
deterministic code (M11), never by a model.

The system is the one described in the brief: 14 modules, each a container on Kubernetes, talking
over HTTP with shared Pydantic contracts (`schemas/`, `schemas@v1`, exported as JSON Schema and
checked in CI). We changed the following:

- **The fine-tuned model is trained and evaluated, but not deployed.** M10's llama.cpp server is
  built and was used for the comparison, but the cluster still scores through the free hosted chain
  behind M5. Deploying needs the GGUF published, which both members have not yet agreed to
  (Sections 5 and 9).
- **Dashboard is a page, not Grafana.** M13 serves `/dashboard` and Prometheus `/metrics`, which the
  guide allows as a cut.
- **Three sources**, not five: Hacker News, GitHub and YC. Product Hunt and Reddit need keys we
  didn't get. Three is the minimum.
- **The critic's claim check has a local fallback in M3** until M12's `/check` is deployed, and the
  trace records which one was used.

![Architecture](architecture.svg)

*Figure 1. Modules and calls. Only M5 (tools) may leave the cluster: it fetches sources for the
scouts and calls the hosted model. Postgres and Redis accept connections only from their services.*

## 2. Modules

| Module | What it does | Owner |
|---|---|---|
| M1 UI | React + Vite, screens U1–U10, served by nginx, API address set at start-up | Rayyan |
| M1 gateway | FastAPI: register/login (JWT), rate limits, validation, runs and SSE events, Discover, Validate, answer, approve, challenge, what-if, compare, evidence, metrics | Wasay |
| M2 | Postgres schema with Alembic: users, profiles, ideas and versions, runs, verdicts; Redis verdict cache keyed by profile, rubric and config versions | Wasay |
| M3 | Validate and Discover state machines: budgets, approval, clarifying question, challenge, trace of every decision | Wasay |
| M4, M5 | Scouts for HN, GitHub and YC; tool layer with allow-list, robots.txt, rate limits, cache, sanitiser and the model proxy | Rayyan |
| M6, M6i | Knowledge base: hybrid search with rerank, citations; ingestion with dedupe, chunking and embedding | Wasay |
| M7 | Niche clustering, monthly series, rising/flat/falling/saturated, gap list | Wasay |
| M8 | Ideator, Gap Analyst and Skeptic; debate of up to 3 rounds in M3 | Wasay |
| M9, M10 | Four parallel scorers with computed features; rubric scoring with validate, retry, abstain | Wasay |
| M10t | Dataset validation, idea-grouped split, tuning-set leakage guard, label drafting and review tools, the Colab training run (Rayyan); training notebook and the model comparison (Wasay) | both |
| M11 | Gates, weighted score, thresholds, confidence, sensitivity, what-if | Rayyan |
| M12 | Claim check, input rail, budget check | Rayyan |
| M13 | Traces, metrics, replay, nightly evaluation Job, drift, dashboard | Wasay |
| M14 | Dockerfiles, Kubernetes, NetworkPolicy, Jenkins (Wasay); GitHub Actions (Rayyan) | both |

**Validate** (M3): intake → assess (M9 runs four scorers in parallel; each searches the KB and asks
M10 to score against its rubric) → an optional clarifying question → budget check → challenge (the
Skeptic objects with evidence; only objections the critic supports count) → verdict (M11) → card.
**Discover** adds gaps from M7, up to three debate rounds (ideate → gaps → Skeptic → critic; a fatal
objection drops an idea and a replacement is requested), approval before going over the call
budget, then Validate for each surviving idea and a ranking.

## 3. Verdict design (M11)

**Gates** come before scoring, in this order. The first failed gate decides the result:

- **Evidence:** at least 3 independent sources on at least 2 platforms. Failing it gives
  INSUFFICIENT EVIDENCE.
- **Feasibility:** the estimated build hours must fit the student's available hours. Failing it
  gives NO-GO.
- **Risk:** no legal or safety blocker. Failing it gives NO-GO.
- **Duplicate:** an existing product for the same users needs differentiation of at least 3.0.
  Failing it gives NO-GO.

When every gate passes, the engine still returns INSUFFICIENT EVIDENCE if any dimension abstained
or overall confidence is below 0.5. It does not guess a missing score.

**Score.** Six dimensions are scored 0–5 against versioned rubrics in `rubrics/`, each with anchors
for every point, the features it uses and worked examples. The weights depend on the student's goal:

| Goal | Demand | Competition | Differentiation | Feasibility | Risk | Learning |
|---|---|---|---|---|---|---|
| startup | 25 | 20 | 20 | 15 | 15 | 5 |
| portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
| course project | 10 | 10 | 15 | 35 | 10 | 20 |

Score = Σ(weight × dimension score) / 5, which runs from 0 to 100.

**Thresholds** (`config/verdict.yaml`, `verdict_config@v1`):

| Condition | Verdict |
|---|---|
| Score ≥ T_go = 70 and no floor breach | GO |
| Score below T_no = 50 | NO-GO |
| In between, or any of the first five dimensions below the floor of 1.5 | PIVOT |

Confidence = 0.7 × mean score confidence + 0.3 × min(1, sources / 5). Each accepted Skeptic
objection lowers its dimension's score by 0.5 (at most 1.0) and its confidence by 0.1.

**Stability.** Sensitivity runs move each weight by ±20% and the least confident score by ±1. If
any of these runs flips the verdict, the card says BORDERLINE. What-if suggestions are the smallest
score changes that would reach GO.

**Worked example** (brief 5.4, `schemas/examples/verdict_5_4.json`, run through the real engine):

- **Input:** portfolio goal; scores 3.5 / 2.0 / 3.0 / 4.0 / 3.5 / 4.5; all gates pass.
- **Result:** score 70.5 and confidence 0.6875, so **GO**.
- **Stability:** 4 of 14 sensitivity runs flip the verdict, so it is **BORDERLINE**. For example,
  feasibility weight 25 → 20 gives 69.87, which is PIVOT.
- **What-if:** raising competition from 2 to 3 gives 73.5, a stable GO.

**Tuning.** `eval/verdict/labelled_set.yaml` holds 30 real ideas with student profiles: 24 from
the KB (none of them used for M10t training) and 6 hand-written edge cases. Each idea was run
through M9 once and its scores frozen, so tuning re-runs only M11. Both members labelled all 30
blind. They agreed on 7 of 30, settled the other 23 together (20 the stricter way), and wrote a
one-line reason for each. Final labels: 15 NO-GO, 7 GO, 6 PIVOT, 2 INSUFFICIENT EVIDENCE.
`eval/verdict/tune.py` searched T_go, T_no, the floor and the evidence gate. Weights were not
fitted: 30 labels are too few for 18 weights. A GO given where people said NO-GO costs extra.

| human ↓ / engine → | GO | PIVOT | NO-GO | INSUF. | | GO | PIVOT | NO-GO | INSUF. |
|---|---|---|---|---|---|---|---|---|---|
| | **before (v1, gate 3/2)** | | | | | **after (v2, gate 1/1)** | | | |
| GO (7) | 0 | 0 | 1 | 6 | | 0 | 1 | 3 | 3 |
| PIVOT (6) | 0 | 0 | 3 | 3 | | 0 | 1 | 5 | 0 |
| NO-GO (15) | 0 | 0 | 4 | 11 | | 0 | 0 | 15 | 0 |
| INSUF. (2) | 0 | 0 | 0 | 2 | | 0 | 0 | 2 | 0 |

**Agreement went from 6/30 (20%) to 16/30 (53%), with no GO-on-NO-GO** in either. The only change
kept in `config/verdict.yaml` (now `verdict_config@v2`) is the evidence gate: 1 source on 1
platform instead of 3 on 2. M9 counts only the evidence a score cites, and the KB is mostly YC,
so most ideas failed the old gate. Changing the thresholds as well gained nothing on top of it,
so they stay at 70 / 50 / 1.5.

**What tuning cannot fix:** the engine still gives no GO, not even for the 7 ideas both people
called GO. The scores themselves run low (Section 5, `docs/evidence/model-comparison.md`), which
is a scoring problem, not a threshold one.

## 4. Knowledge base (M6, M6i, M7)

**Sources and counts.** The scouts collected 1,863 rows through M5 on 2 Dec 2026: YC 1,100,
GitHub 600 and Hacker News Show/Ask 163. Deduplicating by id, URL and normalised name left **1,858
cards in 2,695 chunks**. Each chunk keeps its card id, so every citation (`card_<id>#c<n>`) resolves
to a quote and URL. The snapshot is committed (`data/snapshot/`), so the system never depends on a
website being up.

**Search.** Postgres full-text search (words OR-ed) and pgvector cosine on `bge-small-en-v1.5`
are fused with reciprocal rank fusion. The top 30 are then reranked by a MiniLM cross-encoder.
Filters cover source, niche and date.

**Retrieval results** on 20 hand-written queries, with 124 relevance labels pooled from the top
10 of all four methods (DDR 0002). Claude drafted the labels. Wasay checked q11–q20 and moved one card; q01–q10 still await a human
check, so these figures are preliminary. Measured on 6 Dec on the cluster's KB, which nightly collection
had grown to 2,632 cards:

| Method | recall@5 | MRR@10 | hit@1 |
|---|---|---|---|
| Vector only | 0.430 | 0.707 | 0.55 |
| Keyword only | 0.308 | 0.658 | 0.55 |
| Hybrid (RRF) | 0.537 | 0.797 | 0.65 |
| **Hybrid + rerank** | **0.637** | **0.900** | **0.85** |

The order is the same as on the first 10 queries (hybrid + rerank 0.563 / 0.833 / 0.70), so the
rerank step earns its cost. Labels only cover cards some method retrieved, so absolute recall is
optimistic; the comparison between methods is what counts. The nightly evaluation repeats this
through the live service against `eval/retrieval/baseline.json`.

**Niches (M7).** Clustering the embedded cards gives 30 named niches: 18 flat, 5 saturated, 5
falling and 2 rising. Each has a monthly series and a gap score (complaints relative to products)
that feeds Discover. Many GitHub cards are "startup idea" lists, which form large niches with no
complaints; that is a data-quality limit (Section 9).

## 5. Fine-tuning (M10t)

**Data (done).**
- **Capture:** M9's own scorer code, run on 69 KB ideas, recorded the exact requests it would
  send to M10: 411 `(idea, evidence, dimension)` examples, with no tuning-set idea among them.
- **Drafting:** a hosted model (Gemini via M5) drafted labels with M10's own prompt and checks: a
  retry, then the next model, and a skip when a reply was still invalid. Result: **320 labels for
  67 ideas**; 91 were skipped because the model would not cite any evidence.
- **Hand-check (done, #44):** 10 whole ideas (60 rows), 30 per member, picked for score variety.
  They become the evaluation set. Whole ideas, because the split keeps every checked idea out of
  training. The members changed **39 of the 60 draft scores** (in both directions) and rewrote
  every reason. On average a draft was **0.79 points** away from the human score, and **80%** were
  within 1 point.
- **Split:** `prepare_dataset.py` gives **train 201, validation 59, evaluation 60**. No idea is in
  two splits, and no verdict-tuning idea is in any of them.

**Known limit: score levels are missing.** The brief asks for every score level in every
dimension. After the hand-check, the reviewed data still has no example at these levels
(`prepare_dataset.py --require-acceptance` reports the same nine):

| Dimension | Missing levels |
|---|---|
| demand_pain | 4, 5 |
| competition | 0 |
| differentiation | 3, 4, 5 |
| risk | 0 |
| learning | 4, 5 |

The hand-check filled feasibility 4 and removed the only draft at demand_pain 4. The drafting
model scores harshly (`docs/evidence/model-comparison.md`): differentiation was 0 in 38 of 57
drafts. The KB's evidence often says little about the question asked, which pushes scores down
further. We report the gap rather than inventing examples to fill it.

**Decision: we revise the coverage gate.** Passing `--require-acceptance` would need examples at
those nine levels, and we have no honest way to produce them before the deadline. So the project
trains on the split prepared **without** `--require-acceptance`. That split is a non-accepted
preview: it passes every other check (schema, real evidence ids, idea-grouped split, tuning-set
exclusion) but not coverage. The consequence is stated, not hidden: a model trained on it can
only learn the levels it sees, so it will under-use these nine levels too. The comparison
(below) measures that.

**Training (done, 6 Dec).** QLoRA on **Qwen2.5-1.5B-Instruct** (Apache-2.0, revision `989aa79`).
It is a 1–3B model, as the brief requires, and from the Qwen family, which scored best in our
comparison. We chose it over Qwen3-1.7B because Qwen3's thinking mode gets in the way of JSON-only
replies.
- **Notebook:** `jobs/finetune/train_qlora.ipynb`, using PEFT with TRL `SFTTrainer` on a Colab T4.
  The full record is in `docs/evidence/finetune/`.
- **Settings:** 4-bit nf4 base; LoRA r 16, alpha 32, dropout 0.05 on the attention and MLP
  projections; 3 epochs; learning rate 2e-4, cosine schedule, 5% warmup; effective batch 8; seed 4032.
- **What the loss counts:** only the reply, on exactly M10's prompt.
- **Loss:** validation loss went 0.660 → **0.628** → 0.633 by epoch, while training loss kept
  falling to 0.375. So epoch 3 began to overfit, and the run kept the **epoch-2** model.
- **Output check before export:** 12 of 12 held-out replies passed M10's checks.
- **Export:** merged into the base model and converted to a q8_0 GGUF (1,647 MB) with llama.cpp
  `b5350`, the version M10 serves.
- **GGUF fixes:** making the export work on Colab needed two fixes (#51). One stopped the converter
  from silently writing the wrong rope base (10,000 instead of 1,000,000). The GGUF is now checked
  after conversion.
- **Weights:** not in git and not published. A release needs both members' agreement, which we
  have not given.

**Comparison (done).** `jobs/finetune/compare_models.py` scored the 60 hand-checked evaluation rows
with three models. Each got M10's prompt, checks and retry; the hosted chain also got M10's
next-model try. The local models ran in M10's production container: llama.cpp `b5350`, 2 threads,
2 CPUs. Results and per-row output are in `eval/results/m10t_compare/`.

| | Base Qwen2.5-1.5B | Fine-tuned | Hosted (Gemini lite, M5) |
|---|---|---|---|
| Valid reply, first try | 87% | **100%** | 67% |
| Valid after M10's retries | 87% | **100%** | 75% |
| Cited ids that were supplied | 98% | **100%** | **100%** |
| MAE vs human score | 2.12 | 1.40 | **0.94** |
| Within one point | 31% | 57% | **78%** |
| Mean score (human 2.00) | 2.94 | 1.50 | **2.03** |
| Seconds per score, mean / p95 | 93 / 165 | 84 / 98 | **7.6 / 13.7** |
| Cost per score | $0 | $0 | $0 (free tier) |

On the 39 rows all three scored validly, MAE was base 2.21, fine-tuned 1.49 and hosted 1.00.

- **Fine-tuning helped.** It is the only model that always gave a valid, cited score. It cut the
  base model's error by a third and nearly doubled within-one, mostly on demand_pain (MAE
  3.25 → 1.0), differentiation (2.56 → 1.4) and feasibility (1.57 → 0.8).
- **It is not as accurate as the hosted model,** and on M10's 2-CPU pod it is about 11 times
  slower. So the design M10 already has is the right one: the local model first, because it
  always answers, with hosted as the fallback.
- **Where fine-tuning did not help: it learned the drafts' harshness.**
  - The fine-tuned model gave **0 on 31 of 60 rows**; the humans gave 0 on 9.
  - On competition it gave 0 on 9 of 10 rows, so its competition MAE got worse (2.1 → 2.4). That
    is a level with no training example at all, so it most likely carried over the 0s that
    dominate other dimensions' drafts.
  - Example, row 13 (an industrial-robot idea): the human score is 2, and the base model said 2.
    The fine-tuned model said 0 with the reason "no direct competitors", which on this rubric
    should score high.
  - This is the coverage gap (above) showing up as predicted. More hand-checked data at the
    missing levels is the fix.

## 6. AgenticOps results (M13)

- **Traces.** Every state change, tool call, model call and decision is POSTed to M13 and stored as
  JSONL per run. Each record holds agent, tokens, cost, latency, model, fallback and error.
- **Replay.** A run can be replayed from its trace with no model calls: `python -m src.replay
  <run_id>` re-runs the recorded decision through M11. `run_8d5a82d49e80` replays identically.
  Its trace also shows where the time goes: three KB searches of 3–10 s, then model calls of 9 s to
  237 s while the free tier queued them. One fell back to a second model, and one failed, so its
  dimension abstained.
- **Budgets.** Each run has limits on model calls (40), tokens (120,000) and dollars ($0.15). M3
  stops at the first point a limit is passed, before the next assessment. Discover asks the user
  before validating ideas would pass the call limit. Calls, tokens and cost come back from every
  agent, including M10's usage in `X-LLM-*` headers.
- **Nightly evaluation** (`services/eval`, a Kubernetes Job run by Jenkins):
  - retrieval checked against the baseline (fails on a drop of more than 0.05)
  - the verdict confusion matrix against human labels (an accuracy gate once at least 10 cases are
    labelled)
  - replay of the 20 latest recorded decisions (any difference fails)
  - drift: KB freshness per source, run error and fallback rates, verdicts on the labelled set that
    changed since last night, and the retrieval delta
- **Latest in-cluster run: PASS.** Retrieval equal to the baseline; 4 of 4 recorded decisions
  replayed identically; no drift warnings.
- **Dashboard.** `/dashboard` shows the latest report, its history and recent runs (steps, model
  calls, tokens, cost, fallbacks, errors). Prometheus counters cover cost, tokens, latency per
  agent, fallbacks, errors, blocked injections and cache hits, plus `eval_last_ok`.
- **Prompt and rubric versions.** These are recorded on every score (`rubric_version`) and verdict
  (`verdict_config@v1`). Changing either means a new version and a new evaluation.

## 7. Platform (M14)

**Kubernetes design.** The cluster is k3d (k3s in Docker) with Calico, so NetworkPolicy is
enforced (DDR 0001).

- **Workloads:** one Deployment per module; Postgres as a StatefulSet; a nightly `collect` CronJob
  (scouts, then ingestion); the `eval` Job.
- **Configuration:** ConfigMaps for settings and verdict rules. Secrets are generated inside the
  cluster by `scripts/deploy.sh`, and the model key is copied only from the git-ignored `.env`.
- **Traffic:** Traefik Ingress (`/` → UI, `/api` → gateway). The gateway's HPA runs 2–5 pods at 70%
  CPU.
- **Pod security:** non-root, read-only root filesystems, all capabilities dropped,
  `automountServiceAccountToken: false`.
- **Rollouts:** `maxUnavailable: 0`, readiness probes and a `preStop` delay, so rollouts drop no
  requests.
- **NetworkPolicy:** default-deny egress, DNS and in-namespace traffic allowed, internet only for
  M5 (not private ranges), and Postgres and Redis only from their services. The test script passes
  7 of 7.

**Pipeline.**

- **GitHub Actions** on every pull request: ruff, mypy (on the schemas and Rayyan's services),
  contract export check, the UI's lint, typecheck and tests, and every Python service's tests (one
  job per service, Postgres provided; added by #32, merged at `c580361`). All 13 checks passed on
  #32's own run. Branch protection on `main` requires all 13 checks plus one approval from the
  other member (`docs/evidence/day6/branch-protection.txt`). Before #32, only lint, test,
  contracts and ui existed, and they were made required on 2 Dec.
- **Jenkins** in Docker polls `main` and runs build (every image tagged by commit SHA), push, deploy,
  smoke test and the nightly evaluation. A failure after deploy rolls back exactly the Deployments
  that changed.
- **The rollback in practice:** build 13 failed its smoke test and rolled 13 Deployments back. Build
  14 deployed and passed.
- **Manual demo:** a rollout and `rollout undo` of the gateway answered 348 of 348 requests during
  the change.

**Requests and limits.** We set them from measurement: deploy with a generous temporary limit,
apply realistic load, sample `kubectl top` every 3 s, then set request ≈ idle + margin and limit ≈
peak + 30% (`docs/evidence/resource-measurements.md`). The KB is the example:

- The first estimated 768 Mi limit was OOMKilled under three parallel searches.
- Measuring gave 325 Mi idle and a 769 Mi peak, so we set 400 Mi / 1 Gi and serialised model
  inference.
- The nightly evaluation then exposed a second OOM: one rerank batch of 30 long chunks. Batches of
  8 now peak at 692 Mi.
- At rest the whole system uses about 1.1 GB.

## 8. Engineering process

- **Branches and reviews.** `main` is protected: pull requests only, required checks, one
  approval, and stale approvals dismissed. Of 35 merged pull requests, all 34 into `main` were
  approved by the other member; #22 merged into a feature branch without one. Reviews found real bugs: a destructive test-database
  fixture (#29), the dollar budget never being counted (#30), and Discover continuing past its
  budget (#31). Each fix came with a test that failed before it. Reviews also shaped the
  fine-tuning work: Rayyan's review of the training notebook (#47) required durable checkpoints, a
  gate before publishing weights, pinned dependencies and M10's full reply check; his review of the
  comparison script (#49) made resumed results bind to a run manifest.
- **Contracts first.** Contracts were frozen on Day 1, so both members built against the same
  schemas, and the UI ran on mocks shaped by them.
- **Behaviour tests.** Agent logic is tested with recorded model responses, so the tests run in
  seconds without a model.

## 9. Known limits and next steps

- **The model.** The free hosted models run out of quota. When they do, every scorer abstains and
  runs end as INSUFFICIENT EVIDENCE: honest, but not useful. The fine-tuned model always answers
  validly (Section 5), so serving it first in M10 would fix this. That needs the GGUF published
  (both members' agreement), then `model.txt` set and a redeploy. On M10's 2-CPU pod it takes about
  90 s a score, against 8 s hosted.
- **The fine-tuned model is too harsh.** It gives 0 three times as often as the humans, and it
  scores competition worst of all. This is the coverage gap: nine score levels were missing from
  the training data, which were AI drafts, so it learned their harshness (Section 5). Next:
  hand-check more rows at the missing levels and retrain.
- **Retrieval labels.** The labels for q01–q10 are Claude's drafts and still need a human check
  (Section 4). The q11–q20 labels were checked.
- **Data quality.** Many GitHub cards are idea lists, not products, and the snapshot is a single
  day's scrape, so the drift report flags freshness.
- **M12's claim check** (Rayyan's branch) is looser than M3's local rule. They must agree before it
  is deployed.
- **What-if and challenge re-run the whole Validate.** M3 doesn't yet use M2's verdict cache to
  re-run only what changed.
- **Metrics live in the pod.** Prometheus counters reset when M13 restarts; reports and traces are
  on a volume and survive.

## 10. Contribution

From `git log` and GitHub on `main` at `bd3c701` (6 Dec). Hours and signatures must come
from the members themselves; the table is final only once both have signed.

| Area | Muhammad Wasay Tariq (24I-3071) | Rayyan Hasan (24I-3000) |
|---|---|---|
| Modules owned | M1 gateway, M2, M3, M6/M6i, M7, M8, M9, M10 serving, M13, M14 Docker/k8s/Jenkins | M1 UI, M4, M5, M10t, M11, M12, M14 GitHub Actions |
| Commits on `main` (non-merge) | 75 | 31 |
| Pull requests authored (merged) | 27: #1, #2, #21–#23, #25–#27, #29–#39, #41–#45, #47, #49, #51 | 8: #24, #28, #40, #46, #48, #50, #52, #53 |
| Pull requests approved | 8: all of Rayyan's | 26: all of Wasay's into `main` (#22 went into a branch) |
| Approximate hours | ≈ 60 (3 pm to 2–3 am on 1–4 Dec; 4–5 on Sat 5 Dec; 3 pm to midnight on 6 Dec) | ≈ 60 (3 pm to 2–3 am on 1–4 Dec; 4–5 on Sat 5 Dec; 3 pm to midnight on 6 Dec) |
| Signature | Muhammad Wasay Tariq, 6 Dec 2026 | Rayyan Hasan, 6 Dec 2026 |

## Appendix A. Screenshots

These don't count towards the 10 pages. The system screenshots are from the cluster running `main`
at `115cb21` on 2 Dec. "Rendered" means real command output (also kept in
`docs/evidence/day6/`) drawn as a terminal image rather than captured from a screen.

<div class="shot"><img src="screenshots/01b-branch-protection.png" alt=""><p>1. Protected <code>main</code>: pull requests only, 1 approval, stale approvals dismissed, conversations resolved, no bypass for admins. Taken before #32 merged, when lint, test, contracts and ui were the required checks; the nine per-service checks were added after it merged.</p></div>

<div class="shot"><img src="screenshots/01-pr-review-required.png" alt=""><p>1. A pull request (#32) that cannot merge without an approving review (public view).</p></div>

<div class="shot"><img src="screenshots/02-merge-conflict-resolved-29.png" alt=""><p>2. The merge conflict on PR #29: commit 6bc8acf resolves a conflict in <code>docs/ai-usage-log.md</code> by merging <code>main</code> into the branch.</p></div>

<div class="shot"><img src="screenshots/03a-actions-green.png" alt=""><p>3. A green GitHub Actions run: all 13 checks of PR #32, including the 9 per-service test jobs.</p></div>

<div class="shot"><img src="screenshots/03b-actions-failing.png" alt=""><p>3. A failing GitHub Actions run: the UI job failed on PR #28.</p></div>

<div class="shot"><img src="screenshots/04-jenkins-green-and-failing.png" alt=""><p>4. Jenkins: build #14 green (smoke test 3 min 37 s); build #13 failed its smoke test and rolled back. Eval runs only nightly, so Jenkins marks it as skipped after the failure.</p></div>

<div class="shot"><img src="screenshots/05-all-pods-running.png" alt=""><p>5. All pods running in <code>idea-validator</code> (real <code>kubectl</code> output, rendered).</p></div>

<div class="shot"><img src="screenshots/06-rollout-and-rollback.png" alt=""><p>6. A rollout of the gateway to a new image and <code>rollout undo</code>; 348 of 348 requests answered 200 meanwhile (real output, rendered).</p></div>

<div class="shot"><img src="screenshots/07-networkpolicy-test.png" alt=""><p>7. The NetworkPolicy test: 7 of 7 pass; only M5 reaches the internet (real output, rendered).</p></div>

<div class="shot"><img src="screenshots/08a-ui-start.png" alt=""><p>8. The web interface's start page (signed out).</p></div>

<div class="shot"><img src="screenshots/08b-profile.png" alt=""><p>8. The student profile: skills, hours, weeks, team size, compute, goal and interests; feasibility and learning are scored against it.</p></div>

<div class="shot"><img src="screenshots/08c-discover-approval.png" alt=""><p>8. Discover on "tools for small construction firms": gaps from the knowledge base, ideas from the Ideator, the Skeptic's objections checked by the critic, then a pause for approval before about 36 more model calls.</p></div>

<div class="shot"><img src="screenshots/08c-discover.png" alt=""><p>8. The same Discover run after approval: each surviving idea is assessed by the six scorers and given a verdict.</p></div>

<div class="shot"><img src="screenshots/08c-discover-results.png" alt=""><p>8. Discover's three ideas in the idea history: two PIVOT (65 and 53 / 100) and one INSUFFICIENT EVIDENCE. Taken before the cluster's verdict rules were updated to <code>verdict_config@v2</code>.</p></div>

<div class="shot"><img src="screenshots/08d-verdict-card.png" alt=""><p>8. A verdict card: NO-GO decided by the risk gate (GDPR and anti-discrimination blockers); the duplicate gate also fails (too close to Talentropy.ai). All six dimensions scored and cited.</p></div>

<div class="shot"><img src="screenshots/08e-challenge.png" alt=""><p>8. Challenging a claim: the competition score was challenged and defended, because its cited evidence supports the claim.</p></div>

<div class="shot"><img src="screenshots/08f-whatif-v2.png" alt=""><p>8. What-if version 2 of the NO-GO idea (consent, human review, no automatic ranking): the risk gate now passes, but the duplicate gate still decides NO-GO. Created through the what-if API with a custom change; the UI shows what-if buttons only when one score change could reach GO.</p></div>

<div class="shot"><img src="screenshots/08f-whatif-v2-versions.png" alt=""><p>8. The idea's versions page: version 1 and the what-if version 2, each with its own verdict.</p></div>

<div class="shot"><img src="screenshots/08g-insufficient-evidence.png" alt=""><p>8. INSUFFICIENT EVIDENCE: the hosted model's risk replies cited no evidence even after a retry and the next model, so the system declines to score and lists what is missing.</p></div>

<div class="shot"><img src="screenshots/09a-trace-and-replay.png" alt=""><p>9. The trace of <code>run_8d5a82d49e80</code> and its identical replay from the trace (real output, rendered).</p></div>

<div class="shot"><img src="screenshots/09b-dashboard-eval-and-drift.png" alt=""><p>9, 10. The M13 dashboard: latest evaluation with the retrieval result, verdict vs labels, replay and drift; history; recent runs.</p></div>

<div class="shot"><img src="screenshots/10-finetune-comparison.png" alt=""><p>10. The fine-tuning comparison: base, fine-tuned and hosted models scored on the 60 human-reviewed rows (<code>eval/results/m10t_compare/summary.md</code> on GitHub).</p></div>

**Still to add:** the interface (profile, Discover results, verdict card, challenge, what-if
version 2, INSUFFICIENT EVIDENCE).

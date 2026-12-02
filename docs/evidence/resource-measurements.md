# How requests and limits were set

Method (guide 9.1): deploy with a generous temporary limit, apply a realistic load, sample
`kubectl top pod` every 3 s, then set **request ≈ idle + margin** and **limit ≈ peak + ~30%**.

## KB (M6): measured 2 Dec 2026

| | Memory |
|---|---|
| Idle (models loaded) | 325 Mi |
| Peak: 12 searches, 6 in parallel (embed + rerank 30 chunks each) | **769 Mi** |
| Old limit (estimated, not measured) | 768 Mi → **OOMKilled** during the first real Validate run |
| New request / limit | **400 Mi / 1 Gi** |

The first end-to-end Validate run sent 3 searches at once; ONNX inference allocates working memory
per call, so the pod passed 768 Mi and was OOMKilled (`lastState.terminated.reason: OOMKilled`).
Two fixes: model inference in the KB now runs one call at a time (`KB_MODEL_CONCURRENCY=1`, 2 ONNX
threads), and the limit comes from the measured peak. After the fix: 0 restarts under 6-way
parallel load; 12 queries took 31 s (≈2.6 s each, serialised, on 1 CPU).

Reproduce: sample `kubectl -n idea-validator top pod -l app=kb` every few seconds while 6 threads
inside the cluster POST different queries to `http://kb:8000/search` (the Day 4 PR description has
the exact snippet).

## Other services

Snapshot of `kubectl top pods` right after the KB load test (CPU, memory); the kb row still shows
its peak. The other limits were set before measuring; all stay well under them, and the Day 5
load tests will revisit them.

| Pod | CPU | Memory |
|---|---|---|
| kb-5c5667bd77-n8jd2 | 30m | 769Mi |
| postgres-0 | 15m | 77Mi |
| profile-b44cfcc78-k6vb9 | 4m | 71Mi |
| orchestrator-7bb6c5595b-95v5v | 19m | 63Mi |
| gateway-6b58985bcf-5zfrz | 4m | 48Mi |
| analyst-57d5cdfb8c-8hcz4 | 2m | 46Mi |
| gateway-6b58985bcf-vg87g | 3m | 45Mi |
| validators-76d44d4c6f-jkn5n | 3m | 43Mi |
| agentops-8599b86f7d-jx4hr | 3m | 41Mi |
| tools-7db875ff94-x4tm7 | 3m | 40Mi |
| scorer-74bbf5fd54-trmlr | 3m | 40Mi |
| ideation-75f7fb8bdd-ht4zn | 2m | 38Mi |
| verdict-857b8f8595-zsfwn | 5m | 34Mi |
| critic-75b88d6d5d-vr6j8 | 3m | 33Mi |
| ui-75f57fbbf8-ddg5k | 1m | 14Mi |
| redis-68dfc78695-7r8gr | 15m | 9Mi |

## KB rerank batches: measured 2 Dec 2026 (PR #31)

The first nightly evaluation (10 searches in a row, top 30 each) OOMKilled the KB on the 9th
query: memory climbed 375 → 734 Mi and then past the 1 Gi limit. fastembed reranked all 30
candidates in one batch, and onnxruntime's arena grows to the largest batch it has seen and keeps
it. Reranking in batches of 8 (`KB_RERANK_BATCH`): **peak 692 Mi over two full passes**, same
scores and latency (about 2.5–3.7 s per query).

## All pods at rest: 2 Dec 2026, `main` 115cb21

See `docs/evidence/day6/pods.txt` for requests and limits. `kubectl top pods`: kb 404 Mi, analyst
96 Mi, postgres 78 Mi, orchestrator 75 Mi, profile 72 Mi, validators 52 Mi, scorer 51 Mi, gateway
2 × 47 Mi, ideation 44 Mi, agentops 41 Mi, tools 40 Mi, critic 33 Mi, verdict 33 Mi, ui 11 Mi,
redis 8 Mi: about 1.1 GB in total.

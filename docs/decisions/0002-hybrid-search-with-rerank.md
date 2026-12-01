# 0002: Hybrid search with reranking for the knowledge base (M6)

**Status:** Accepted (2 Dec 2026) · **Owner:** Muhammad Wasay Tariq

**Context.** Every score and claim must cite evidence from the knowledge base, so retrieval
quality directly limits verdict quality. Our 1,858 cards (Hacker News Show/Ask, GitHub, YC) are
short and uneven: YC one-liners, GitHub descriptions, long HN posts. Queries are natural-language
problem statements ("students struggle to study from long lecture videos").

**Options.**
1. Vector only (pgvector cosine on `bge-small-en-v1.5`).
2. Keyword only (Postgres full-text, words OR-ed, `ts_rank_cd`).
3. Hybrid: both, fused with reciprocal rank fusion (k = 60).
4. Hybrid + cross-encoder rerank of the top 30 (`ms-marco-MiniLM-L-6-v2`).

**Measured** on 10 hand-written queries (`eval/retrieval/queries.yaml`), 78 relevance labels
pooled from the top 10 of all four methods:

| Method | recall@5 | MRR@10 | hit@1 |
|---|---|---|---|
| Vector only | 0.320 | 0.717 | 0.50 |
| Keyword only | 0.277 | 0.570 | 0.40 |
| Hybrid (RRF) | 0.490 | 0.783 | 0.60 |
| **Hybrid + rerank** | **0.563** | **0.833** | **0.70** |

**Decision.** Option 4. Hybrid + rerank is best on every metric: +76% recall@5 over vector
only. Keyword search finds exact product and technology names that embeddings blur; vectors
find paraphrases that share no words; the reranker reads query and chunk together.

**What we learned on the way.** The first run used `websearch_to_tsquery`, which ANDs every
word, so keyword search matched almost nothing and hybrid was identical to vector-only.
Switching to OR-ed words fixed it. Our first labels were also pooled without the reranker's
results, which made reranking look worse (0.695 vs 0.725 recall@5) only because its new
finds were unlabelled. Pooling every method fixed that.

**Cost.** Two ONNX models in the KB image (~250 MB, baked in, since only M5 may reach the
internet), ~400 MB RAM, and the rerank step adds roughly 100–200 ms per query on CPU. Ingesting
1,858 cards takes about 5 minutes on a laptop CPU, so the CI retrieval gate takes about 5 minutes.

**Limits.** 10 queries (Rayyan adds 10 more to reach the required 20); labels only cover
pooled cards, so absolute recall is optimistic; labels were drafted by AI and need a human
check (see AI use). The gate (`eval/retrieval/test_retrieval_gate.py`) fails a PR if recall@5
or MRR@10 drops more than 0.02 below `eval/retrieval/baseline.json`.

**AI use.** Code, queries and the first relevance judgments were drafted by Claude Code. The
judgments are marked `labelled_by: claude (AI); human check pending` in `queries.yaml` until a
team member reviews them.

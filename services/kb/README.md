# M6 Knowledge Base (RAG)

Owner: Wasay. Searchable memory of idea cards and the source of every piece of evidence.

| Endpoint | What |
|---|---|
| `POST /search` | `SearchRequest` -> `SearchResponse`: hybrid retrieval, reranked, with filters (source, niche, date) |
| `GET /evidence?ids=card_x#c0,...` | Resolve citation ids to quote + source + URL (verdict-card links) |
| `GET /stats` | Totals, per-source freshness (% fetched in 30 days), top niche tags, last ingestion runs |
| `GET /health`, `GET /ready` | Ready = Postgres reachable and models loaded |

**How search works.** Each card is cleaned (HTML stripped), turned into a document (name,
summary, body) and split into ~700-character chunks with overlap; each chunk keeps the citation
id `card_<id>#c<n>`. Retrieval runs two searches over the chunks, Postgres full-text
(`websearch_to_tsquery`, GIN index) and pgvector cosine (`BAAI/bge-small-en-v1.5`, 384-d,
HNSW index), fuses them with reciprocal rank fusion, then reranks the top 30 with a
cross-encoder (`ms-marco-MiniLM-L-6-v2`). Both models run on CPU via ONNX (`fastembed`) and
are baked into the image, because only M5 may reach the internet.

**Tables** (own Alembic history, `kb_alembic_version`): `kb_cards`, `kb_card_sources`,
`kb_chunks` (embedding + generated `tsvector`), `kb_ingestion_runs`.

```powershell
cd services/kb
alembic upgrade head
python -m src.ingest ../../data/snapshot/cards.jsonl.gz
uvicorn src.main:app --port 8010
python -m pytest -q
```

Retrieval quality: [`eval/retrieval`](../../eval/retrieval) (queries, labels, baseline, CI gate).

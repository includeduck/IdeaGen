# Data snapshot

So the system never depends on a website being up (guide 5).

| File | What | Rows |
|---|---|---|
| `cards.jsonl.gz` | Raw scout output, one `IdeaCard` per line (HN 163, GitHub 600, YC 1,100), scouted 2 Dec 2026 through M5 | 1,863 |
| `kb_chunks.jsonl.gz` | KB export after ingestion: one evidence chunk per line (`evidence_id`, `card_id`, `card_name`, `quote`, `source`, `url`, `niche_tags`, `published_at`). Input for the M10t dataset builder | 2,695 |

Rebuild the KB from the snapshot: `cd services/kb && python -m src.ingest ../../data/snapshot/cards.jsonl.gz`
(1,858 cards after dedupe). Re-export chunks after a new ingestion if the M10t data should follow.

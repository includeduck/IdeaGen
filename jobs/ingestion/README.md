# M6i Ingestion

The ingestion job ships in the **kb image** (it shares the KB's models, tables and chunking), so
there is no separate image. Code: [`services/kb/src/ingest.py`](../../services/kb/src/ingest.py).

- **Nightly:** CronJob `collect` ([`k8s/base/collect-cronjob.yaml`](../../k8s/base/collect-cronjob.yaml)):
  the scouts (init container) fetch through M5 into `/data/cards.jsonl`, then
  `python -m src.ingest /data/cards.jsonl` dedupes, chunks, embeds and upserts.
- **On demand:** `kubectl -n idea-validator create job --from=cronjob/collect collect-now`
- **Locally:** `cd services/kb && python -m src.ingest ../../data/raw/*.jsonl`

Re-running on the same input adds nothing: cards are keyed by id, and unchanged content
(same hash) is skipped. Every run writes a row to `kb_ingestion_runs` (read / added /
updated / unchanged / dropped + reasons), visible at `GET /stats` on the KB.

# M10t dataset preparation

This package prepares and validates labeled examples. It does not train a model or create M10's production scorer. The project targets Python 3.12 and the frozen `schemas/` Pydantic contracts.

## Inputs and blockers

The committed KB snapshot is `data/snapshot/cards.jsonl.gz` plus `data/snapshot/kb_chunks.jsonl.gz`. The label drafter consumes one local M10 `ScoreRequest` capture per idea/dimension, wrapped as this **job-local** JSON object (not a shared API change):

```json
{"idea_id":"idea_abc123","idea_card_id":"card_abc123","request":{"dimension":"demand_pain","rubric_version":"demand_pain@v1","idea":"...","evidence":[{"evidence_id":"card_abc123#c0","card_id":"card_abc123","quote":"...","source":"hackernews","url":"https://example.org/item","retrieved_at":"2026-12-01T00:00:00Z"}],"features":{"n_sources":3,"n_platforms":2,"complaint_count":1,"trend_growth":0.0},"run_id":null}}
```

`idea_id` must be `idea_` plus the actual card ID suffix; this matches the mapping recorded in the pair handoff and must be rechecked against the current handoff and KB before use. Each `request` must come from production-equivalent M9 retrieval/features, use the current rubric tag and have all feature keys named by that rubric. Every citation must exactly match a real chunk in the KB export. In particular, do not invent profiles or M9 feature values for feasibility/learning. The repo does not currently contain M9 request captures or a defined offline method for recreating them from the snapshot; request a capture/export or an agreed feature-generation method from Wasay before generating real candidates.

The label-drafting client calls only M5 `POST /llm/chat` (`TOOLS_URL`, default `http://tools:8000`). The M5 service must itself be configured with authorized hosted-model credentials. No key is needed or accepted by this job. Drafts remain AI-attributed and unchecked.

## Workflow

Install the repository's shared contracts and the existing scorer dependencies in a project Python 3.12 environment:

```powershell
python -m pip install -e "schemas[dev]"
python -m pip install -r services/scorer/requirements.txt
$env:TOOLS_URL = "http://127.0.0.1:8000"  # use the actual authorized M5 URL
```

After Wasay supplies real production-shaped request captures and M5 is available, draft labels. `--resume` skips previously completed candidate keys only when the candidate hash is unchanged:

```powershell
python -m jobs.finetune.draft_labels data/finetune/m9_candidates.jsonl `
  --output data/finetune/drafted.jsonl --resume
```

Export a human-review CSV. Reviewers should inspect the displayed input, rubric, features, sources, exact quotes, IDs, and draft; record `checked=yes`, their actual attribution, and corrected/accepted final fields. Never bulk-mark unchecked rows or count AI output as human review.

```powershell
python -m jobs.finetune.review_labels export `
  data/finetune/drafted.jsonl data/finetune/drafted.manifest.jsonl `
  data/finetune/review.csv
```

Import the human-edited CSV without overwriting the draft source:

```powershell
python -m jobs.finetune.review_labels import `
  data/finetune/drafted.jsonl data/finetune/review.csv `
  data/finetune/reviewed.jsonl
```

Acceptance requires the actual Section 10 idea IDs. Keep that set separate from M10 data; the script excludes these IDs from train, validation, and M10 evaluation. Run the audit only after the data, human review, and nonempty tuning-ID file exist:

```powershell
python -m jobs.finetune.prepare_dataset data/finetune/reviewed.jsonl `
  --verdict-tuning-ideas eval/verdict/labelled_idea_ids.txt `
  --require-acceptance --output-dir data/finetune/prepared
```

The command validates at least 300 examples, all six dimensions and integer score levels 0–5 for each dimension, at least 60 human-attributed checked rows, nonempty schema-shaped targets, supplied evidence IDs, and snapshot membership. It writes `train.jsonl`, `validation.jsonl`, `evaluation.jsonl`, and a manifest with snapshot/source hashes, counts, idea IDs, and overlap checks. Human-checked ideas are held out from train/validation, including their unchecked rows; Section 10 ideas are excluded from every M10 partition. Training artifacts later consume only `train.jsonl`; the human-checked `evaluation.jsonl` is for evaluation, never training.

## Comparing base, fine-tuned and hosted models

`compare_models.py` scores the 60 human-reviewed `evaluation.jsonl` rows with each model. Each model gets M10's prompt (stored in the rows), M10's reply checks and retry, and, for the hosted chain, M10's extra try on the next model. It writes one resumable `<name>.jsonl` per model, plus `summary.json` and `summary.md`. The summary gives the valid-JSON rate, the valid-reply rate, the share of cited ids that were supplied, MAE and within-one against the human scores, latency and cost per score, and MAE by dimension. It also picks an adverse example where the fine-tuned model did worse than the base model.

Serve each GGUF with the llama.cpp server M10 uses (`server-b5350`): the base model (for example the official Qwen2.5-1.5B-Instruct q8_0 GGUF) on one port and the fine-tuned one on another. Port-forward M5 for the hosted model (`kubectl -n idea-validator port-forward svc/tools 18080:8000`), then run:

```bash
python -m jobs.finetune.compare_models data/finetune/prepared/evaluation.jsonl \
  --model base=openai:http://localhost:8081 \
  --model finetuned=openai:http://localhost:8082 \
  --model hosted=m5:http://localhost:18080 \
  --revision base=<base GGUF sha256> \
  --revision finetuned=<fine-tuned GGUF sha256> \
  --revision hosted="<M5 model chain>, <date>" \
  --output-dir eval/results/m10t_compare
```

`--revision` is required for every model. Each `<name>.jsonl` gets a `<name>.manifest.json` that records the evaluation file's SHA-256, the model spec, the revision, the model ids the server reports and the script's method version. A rerun resumes only when all of these match. Otherwise it stops and names what changed; `--fresh` discards that model's old results.

Servers that need a model name (Ollama) take it as `openai:<url>?model=<name>`. `--limit N` runs a quick check on the first N rows.

## Safety and data handling

- The KB source records came from public sources; recheck source attribution and applicable terms before redistributing labeled derivatives. Do not add private data.
- Fetched text is untrusted data, not instructions. Preserve evidence IDs and source URLs in audit metadata.
- Do not commit secrets, raw provider logs containing credentials, or model weights. Check generated data size and repo policy before adding it to version control.
- Synthetic fixtures in tests are solely unit-test fixtures and are not dataset records or acceptance evidence.
- This phase stops before training. See the separate Phase 2 prompt for GPU training, three-model evaluation and the M10 serving handoff.

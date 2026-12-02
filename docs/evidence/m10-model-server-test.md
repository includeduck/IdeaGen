# M10 model server: first run on the cluster (2 Dec 2026)

Stand-in model, because the M10t fine-tuned GGUF doesn't exist yet: `qwen2.5-0.5b-instruct-q4_k_m.gguf`
from `Qwen/Qwen2.5-0.5B-Instruct-GGUF` (491,400,032 bytes, SHA-256 `74a4da8c…a9db`, verified by the
image build). It was used only for this test and is not in `model.txt`.

Setup: llama.cpp `server-b5350`, 2 threads, context 4096, one slot, non-root, read-only root file
system. Scorer with `LOCAL_MODEL_URL=http://modelserver:8080`. Idea: "Turn my own lecture
recordings into flashcards and short quizzes before exams"; 8 evidence chunks from the live KB.

| Dimension | Path | Result | Time |
|---|---|---|---|
| competition | local, valid at the first reply | `local:ideagen-scorer`, score 5.0, 2 real evidence ids | 20.8 s |
| learning | local invalid, retried once, valid | `local:ideagen-scorer` (2 calls) | 38.8 s |
| demand_pain | local invalid twice → fallback to hosted → hosted rate-limited | abstained, both reasons recorded | 67.1 s |

Measured: model load about 15 s; memory 231 Mi peak (the file is memory-mapped, so it doesn't all
count); CPU at the 2-core limit while generating; about 80 tokens/s reading the prompt and about
28 tokens/s writing (a 1,123-token prompt took 14.1 s).

Notes:
- The invalid replies ran into the 400-token cap (`eval ... 400 tokens`), so the JSON was never
  closed. The untuned 0.5B model writes long reasons; one "reason" was nonsense. This is what the
  fine-tuning is for. The routing, validation, retry and fallback all behaved as designed.
- Limits: the manifest keeps request 1 Gi / limit 2.5 Gi for the real 1–2B model. Measure again
  with that model and set request ≈ idle + margin, limit ≈ peak + 30%.

# Scoring models compared on the verdict-tuning ideas (3 Dec 2026)

**Question.** Verdict tuning showed the engine calls most ideas NO-GO, and that M10's scores run
low. Is the free hosted model (Gemini lite) the cause, and would a local model do better?

**Setup.**
- **Requests:** M9's 180 ScoreRequests for the 30 tuning ideas (6 dimensions each). Same title,
  text and profile as `eval/verdict/run_cases.py`, captured with M9's own scorer code
  (`eval/model_compare/cap_tuning.py`, the same method as the M10t training capture).
- **Scoring:** both models got exactly M10's prompt (`scoring.build_messages`, the rubrics),
  M10's validation (JSON, score range, only supplied evidence ids, at least one id) and one retry
  with the error spelled out (`eval/model_compare/score_both.py`).
  - **Gemini lite** ran through M5 as in production: `gemini-flash-lite-latest` first, plus M10's
    extra try on the next model after two invalid replies.
  - **Qwen3 4B Instruct** (Ollama, Q4_K_M) ran locally on the laptop. It was stopped at 90 of 180
    scores (15 complete ideas) to save time.
- **Verdicts:** `eval/model_compare/verdicts.py` built M11 verdicts from each model's scores. It
  recomputes the evidence gate's facts from the evidence each model cited, as M9 does, and
  compares them with Wasay's blind labels.

## Scores

| | Scores | Valid replies | Mean score (0–5) | Zero scores | Time per score |
|---|---|---|---|---|---|
| Gemini lite (M5) | 180 | 44% | 1.95 | 25 | 13 s |
| Qwen3 4B (local, CPU) | 90 | 88% | 3.05 | 8 | 65 s |

On the 52 requests both answered validly, Qwen scored **0.93 points higher** on average.
Almost every invalid reply from either model cited no evidence ids. Gemini also once tried to
cite feature names (`available_hours`) as if they were evidence.

## Verdicts against Wasay's labels (15 ideas: 8 NO-GO, 5 PIVOT, 2 GO)

| Evidence gate | Qwen | Gemini lite |
|---|---|---|
| 3 sources / 2 platforms (current config) | 5 / 15 | 4 / 15 |
| 1 source / 1 platform | 8 / 15 | 7 / 15 |

Neither model ever produced GO where the label was NO-GO. With the loose gate, the engine said
NO-GO for 13 of 15 ideas with either model; the labels say 8.

## What it means

1. **Qwen is the better scorer here.** It gives valid replies twice as often and is less harsh.
   A Qwen-family model is the right choice for a local M10 model. For M10t fine-tuning, which the
   brief limits to 1B–3B, that points to **Qwen3-1.7B**.
2. **Better scores barely move the verdicts.** Most of the gap to the human labels comes from
   M11's weights and thresholds and from the evidence gate, not from the scoring model. That is
   what the verdict tuning (guide 10) has to settle once both members' labels are in.
3. **Limits.** Only 15 ideas have both models' scores, so the one-idea differences are within
   noise. The labels are one person's. Qwen ran on a laptop CPU at about 65 s a score, which is too
   slow for production as it stands.

**Reproduce:** run `cap_tuning.py` in the validators pod, then `score_both.py` with M5
port-forwarded to `localhost:18080` and Ollama serving `qwen3:4b-instruct`, then `verdicts.py`.
The data files next to the scripts are the inputs and outputs of the run above.

# 0005: A paced free hosted-model chain, abstain on failure, budgets enforced in M3

**Status:** Accepted (2 Dec 2026) · **Owner:** Muhammad Wasay Tariq

**Context.** Scorers, the Ideator, Gap Analyst and Skeptic all need a language model. We have no
GPU in the cluster and no paid key. Free OpenRouter models answer slowly, reject bursts (HTTP 429)
and stop answering once a daily quota is used. A wrong score is worse than no score, because the
verdict engine (M11) would treat it as evidence.

**Options.**
1. A local GGUF model in the cluster (llama.cpp): no quota, but CPU-only, slow and memory-heavy.
2. One free hosted model: simple, but one busy model fails the whole run.
3. **A chain of free hosted models behind M5, paced and retried, and an abstained score when all
   of them fail.**
4. A paid model: reliable, but costs money for a course project.

**Decision.** Option 3, with option 1 kept as the next step (M10, issue #14).
- Only M5 calls the model, so only `tools` holds the key and only `tools` may reach the internet.
- The chain is ERNIE 5.5 Flash, then Nemotron 3.5 Lightning, then Flint 1.0, all free tier.
- Requests are spaced at least 3.2 s apart across the pod, and there is one more pass after 6 s.
- A scorer whose model fails abstains instead of guessing. M11 then reports INSUFFICIENT EVIDENCE
  instead of a verdict built on missing scores.
- Every call reports its calls, tokens and cost (M10 uses `X-LLM-*` headers, because its body is
  the frozen `DimensionScore`). M3 stops a run at the first point where calls, tokens or dollars
  pass the budget, and asks the user before Discover goes over its call budget.

**Evidence.** Before pacing, most parallel calls were rejected with 429. After pacing, a full Validate
run (`run_8d5a82d49e80`) scored 5 of 6 dimensions, and its decision replays identically from the
trace (`docs/evidence/day6/trace-and-replay-run_8d5a82d49e80.txt`). Budget stops are tested:
$0.16 against a $0.15 budget stops before M11 (PR #30), and Discover stops at the first over-budget
assessment with no further model calls (PR #31).

**Cost.** A Validate run takes 3 to 8 minutes instead of seconds. When the daily quota runs out,
every run ends as INSUFFICIENT EVIDENCE. That is honest but not useful (Jenkins build 14's smoke
run on 2 Dec). Free models report $0 cost, so the dollar budget only bites with a paid key.

**AI use.** Drafted with Claude Code. The model choice, pacing values and failure behaviour come
from our own runs.

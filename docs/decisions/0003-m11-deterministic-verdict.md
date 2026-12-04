# 0003: Deterministic M11 verdict policy

**Status:** Implemented on `main`; pair review/acceptance pending.
**Owner:** Rayyan Hasan (24I-3000).

## Decision

Keep verdict classification deterministic and in M11. Apply configured gates and weighted dimension scoring, thresholds, confidence/abstention, challenge penalties, sensitivity/BORDERLINE classification and what-if calculations according to the frozen contracts and worked example. An LLM or retrieval result does not directly choose the verdict.

## Evidence and limits

Implementation and tests are in `services/verdict/`; the worked example is `schemas/examples/verdict_5_4.json`. The example and edge-case tests cover the documented 70.5 GO result, confidence, sensitivity and what-if behavior. This record does not claim pair approval or a shared threshold tuning exercise. Threshold changes remain coordinated work if the pair later agrees to tune them.

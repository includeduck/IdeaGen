# Evaluation (M13) and verdict tuning (M11)

## Nightly harness

`services/eval` runs as the Kubernetes Job `eval` (`k8s/eval-job.yaml`). Jenkins' nightly build
(cron `H 2 * * *` in `jenkins/casc.yaml`) runs it through `scripts/check_eval.sh`. You can also run
it by hand at any time:

```
scripts/check_eval.sh            # eval image tag defaults to the git HEAD
```

| Check | What | Fails the night when |
|---|---|---|
| retrieval | labelled queries (`eval/retrieval/queries.yaml`) through M6 `/search` | recall@5 or MRR@10 is more than 0.05 below `baseline.json` |
| verdict | `eval/verdict/labelled_set.yaml` through M11: confusion matrix, accuracy, macro-F1 | accuracy is below 0.5 once at least 10 cases are labelled (v2 reaches 0.53) |
| replay | the last 20 recorded decisions are re-run through M11 | any verdict, score, confidence, stability or weakest dimension differs |
| drift | KB freshness per source, run error and fallback rates, labelled-set verdict changes and retrieval deltas compared with the previous report | never (warnings only) |

M13 stores each report (`POST /eval/reports`, kept on the trace volume) and serves them at
`/dashboard`, along with the history and recent runs. The `eval_last_ok` gauge is on `/metrics`.

```
kubectl -n idea-validator port-forward svc/agentops 8099:8000
# then open http://localhost:8099/dashboard
```

## The verdict-tuning set (guide section 10)

`eval/verdict/labelled_set.yaml` has 30 real ideas, each with a student profile: 24 taken from
KB cards and 6 hand-written edge cases (a clear duplicate, an infeasible build, a thin-evidence
niche, a risky one). `python eval/verdict/run_cases.py select` made it. It picks KB ideas that are
not in the M10t training capture and writes `labelled_idea_ids.txt`, the list the fine-tuning
dataset must exclude.

**Run once:** `run_cases.py run`, inside the cluster, sends every idea through M9 and freezes its
VerdictRequest (scores and gate facts) in `eval/verdict/requests.jsonl`. Tuning only changes M11,
so `tune.py` and the nightly evaluation re-run M11 on these frozen requests: no model calls, and
the same answer every time.

**Label (people, not the model):** Wasay labels v01 to v15 and Rayyan labels v16 to v30. For each
case, read the idea and its profile and write the verdict you would give this student in `label`
(`GO`, `PIVOT`, `NO-GO` or `INSUFFICIENT_EVIDENCE`), with your name in `labelled_by`. Label
blind: don't open `requests.jsonl` or run the system first.

## Tuning

```
python eval/verdict/tune.py            # matrix now, best thresholds found, matrix after
python eval/verdict/tune.py --write    # write them to config/verdict.yaml and bump its version
```

The script searches only `T_go`, `T_no` and `floor`; thirty labels are too few to fit 18 weights.
Calling GO where a person said NO-GO is the worst mistake (guide 10.3), so the script reports
that count on its own, and each one costs 0.1 accuracy points when it compares thresholds. It
suggests a change only when that score improves by at least 0.05. Paste the before and after
matrices into the PR that changes `config/verdict.yaml`.

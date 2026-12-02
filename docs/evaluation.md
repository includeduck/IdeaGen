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
| verdict | `eval/verdict/labelled_set.yaml` through M11: confusion matrix, accuracy, macro-F1 | accuracy is below 0.7 once at least 10 cases are labelled |
| replay | the last 20 recorded decisions are re-run through M11 | any verdict, score, confidence, stability or weakest dimension differs |
| drift | KB freshness per source, run error and fallback rates, labelled-set verdict changes and retrieval deltas compared with the previous report | never (warnings only) |

M13 stores each report (`POST /eval/reports`, kept on the trace volume) and serves them at
`/dashboard`, along with the history and recent runs. The `eval_last_ok` gauge is on `/metrics`.

```
kubectl -n idea-validator port-forward svc/agentops 8099:8000
# then open http://localhost:8099/dashboard
```

## Labelling the verdict set (people, not the model)

`eval/verdict/labelled_set.yaml` has 30 cases. Wasay labels v01 to v15 and Rayyan labels v16
to v30. For each case, read the scores, evidence counts and gate facts. Then write the verdict
you would give in `label` (`GO`, `PIVOT`, `NO-GO` or `INSUFFICIENT_EVIDENCE`) and your name in
`labelled_by`. Label blind: don't run the engine first.

You can add real decisions from the cluster too:

```
kubectl -n idea-validator cp $(kubectl -n idea-validator get pod -l app=agentops -o name | cut -d/ -f2):/traces traces
python eval/verdict/make_cases.py --from-traces traces
```

## Tuning

```
python eval/verdict/tune.py            # matrix now, best thresholds found, matrix after
python eval/verdict/tune.py --write    # write them to config/verdict.yaml and bump its version
```

The script searches only `T_go`, `T_no` and `floor`. Thirty labels are too few to fit 18 weights.
It suggests a change only when accuracy improves by at least 0.05. Paste the before and after
matrices into the PR that changes `config/verdict.yaml`.

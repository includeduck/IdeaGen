# Screenshots for the submission (brief section 6.3)

Each image needs a one-line caption, as in report Appendix A. Save the images as
`docs/report/screenshots/NN-name.png`. Text evidence for most of them is already in
`docs/evidence/day6/`.

| # | What | How to get it | Who |
|---|---|---|---|
| 1 | Protected `main` and a pull request with required checks | GitHub → Settings → Branches (rule for `main`); then PR #31 or #32 → Checks | Wasay |
| 2 | The merge-conflict pull request | Not done as planned yet (the `T_go` exercise in plan §6). Otherwise, the history of #29: commit 6bc8acf resolved a real conflict in `docs/ai-usage-log.md` | both |
| 3 | A green and a failing GitHub Actions run | Green: PR #32's run. Failing: https://github.com/includeduck/IdeaGen/actions/runs/46726523806 | Rayyan / Wasay |
| 4 | A green and a failing Jenkins run | http://localhost:8090/job/ideagen/ → build 14 (green) and build 13 (failing, with the automatic rollback in its console) | Wasay |
| 5 | All pods running | `kubectl -n idea-validator get pods` | Wasay |
| 6 | A rollout and a rollback | Terminal output in `docs/evidence/day6/rollout-rollback.txt`; to show it live: `kubectl -n idea-validator set image deploy/gateway gateway=ideagen-registry:5050/gateway:day5`, `rollout status`, then `rollout undo` | Wasay |
| 7 | The NetworkPolicy test | `bash scripts/networkpolicy_test.sh` (7/7 PASS) | Wasay |
| 8 | The interface: profile, Discover results, verdict card, challenge, what-if version 2, INSUFFICIENT EVIDENCE | http://localhost:8081/. Needs a working model for real scores (only INSUFFICIENT EVIDENCE works while the free quota is spent) | Rayyan (UI owner) |
| 9 | A trace, the dashboard and a drift report | `kubectl -n idea-validator port-forward svc/agentops 8099:8000`; http://localhost:8099/dashboard; trace: `kubectl -n idea-validator exec deploy/agentops -- python -m src.replay run_8d5a82d49e80` | Wasay |
| 10 | The retrieval result and the fine-tuning comparison | Retrieval: the table in DDR 0002 or the dashboard's retrieval section. Fine-tuning: not run yet | Wasay / Rayyan |

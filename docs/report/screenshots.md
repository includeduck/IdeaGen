# Screenshots for the submission (brief section 6.3)

Each image needs a one-line caption, as in report Appendix A. Images go in
`docs/report/screenshots/`. "Rendered output" means real command output (also kept in
`docs/evidence/day6/`) rendered as a terminal-style image, not a capture of a screen.

## Taken (2 Dec 2026; the cluster ran `main` at 115cb21)

| File | Caption |
|---|---|
| `01b-branch-protection.png` | Branch protection for `main`: PRs only, 1 approval, stale approvals dismissed, conversations resolved, no bypass. Taken before #32 merged, when lint/test/contracts/ui were required; the 9 service checks were added after (captured by Wasay) |
| `01-pr-review-required.png` | PR #32: GitHub requires an approving review before merging (public view) |
| `02-merge-conflict-resolved-29.png` | Commit 6bc8acf on PR #29: a real merge conflict in `docs/ai-usage-log.md`, resolved by merging `main` |
| `03a-actions-green.png` | A green GitHub Actions run: all 13 checks of PR #32, including the 9 per-service test jobs |
| `03b-actions-failing.png` | A failing GitHub Actions run: the UI job failed on PR #28 |
| `04-jenkins-green-and-failing.png` | Jenkins Stage View: build #14 green (smoke test 3 min 37 s), build #13 failed at the smoke test and was rolled back; Eval runs only nightly, so Jenkins shows it as skipped-after-failure (captured by Wasay) |
| `05-all-pods-running.png` | All pods running in namespace `idea-validator` (rendered output of `kubectl get pods`) |
| `06-rollout-and-rollback.png` | Gateway rollout to a new image and `rollout undo`, with 348 of 348 requests answered 200 meanwhile (rendered output) |
| `07-networkpolicy-test.png` | NetworkPolicy test: 7 of 7 pass; only M5 reaches the internet (rendered output) |
| `08a-ui-start.png` | The web interface's start page, signed out |
| `09a-trace-and-replay.png` | The trace of `run_8d5a82d49e80` and its identical replay (rendered output) |
| `09b-dashboard-eval-and-drift.png` | M13 dashboard: latest evaluation (retrieval, verdict vs labels, replay, drift), history and recent runs |
| `10-finetune-comparison.png` | Fine-tuning comparison: `eval/results/m10t_compare/summary.md` on GitHub (`main`), base vs fine-tuned vs hosted on 60 human-reviewed rows (taken 6 Dec 2026) |
| `08b-profile.png` | The student profile: skills, hours, weeks, team size, compute, goal and interests; feasibility and learning are scored against it. (taken 6 Dec 2026, test account) |
| `08c-discover-approval.png` | Discover on "tools for small construction firms": gaps from the knowledge base, ideas from the Ideator, the Skeptic's objections checked by the critic, then a pause for approval before about 36 more model calls. (taken 6 Dec 2026, test account) |
| `08c-discover.png` | The same Discover run after approval: each surviving idea is assessed by the six scorers and given a verdict. (taken 6 Dec 2026, test account) |
| `08c-discover-results.png` | Discover's three ideas in the idea history: two PIVOT (65 and 53 / 100) and one INSUFFICIENT EVIDENCE. Taken before the cluster's verdict rules were updated to `verdict_config@v2`. (taken 6 Dec 2026, test account) |
| `08d-verdict-card.png` | A verdict card: NO-GO decided by the risk gate (GDPR and anti-discrimination blockers); the duplicate gate also fails (too close to Talentropy.ai). All six dimensions scored and cited. (taken 6 Dec 2026, test account) |
| `08e-challenge.png` | Challenging a claim: the competition score was challenged and defended, because its cited evidence supports the claim. (taken 6 Dec 2026, test account) |
| `08f-whatif-v2.png` | What-if version 2 of the NO-GO idea (consent, human review, no automatic ranking): the risk gate now passes, but the duplicate gate still decides NO-GO. Created through the what-if API with a custom change; the UI shows what-if buttons only when one score change could reach GO. (taken 6 Dec 2026, test account) |
| `08f-whatif-v2-versions.png` | The idea's versions page: version 1 and the what-if version 2, each with its own verdict. (taken 6 Dec 2026, test account) |
| `08g-insufficient-evidence.png` | INSUFFICIENT EVIDENCE: the hosted model's risk replies cited no evidence even after a retry and the next model, so the system declines to score and lists what is missing. (taken 6 Dec 2026, test account) |

## Still needed

| # | What | How | Who |
|---|---|---|---|
| 2 | The merge-conflict PR (if doing the planned one) | The `T_go` exercise in plan §6; or caption #29 as above | both |
| 4 | (optional) build #13's console showing the rollback | http://localhost:8090/job/ideagen/13/console, the end of the log | Wasay |

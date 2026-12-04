# 0004: M10t data split and leakage boundary

**Status:** Tooling implemented; dataset acceptance blocked by missing labels.
**Owner:** Rayyan Hasan (24I-3000).

## Decision

Split examples by `idea_id`, so one idea cannot appear in both training and held-out partitions. Exclude all supplied verdict-tuning idea IDs from both partitions. Require explicit tuning IDs for acceptance mode. Validate the project's minimum example, human-check, dimension and score coverage before calling a dataset accepted. The tuning set is for threshold/config evaluation only and must never be used for training.

## Evidence and limits

Implementation/tests are in `jobs/finetune/prepare_dataset.py` and `jobs/finetune/tests/`. They verify split grouping, tuning-ID exclusion and acceptance rules on synthetic test fixtures. No actual labeled training dataset or tuning-ID file is present on this branch, so no real acceptance counts, leakage audit, training run, or model metric is claimed.

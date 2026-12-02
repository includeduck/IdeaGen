"""Verdict tuning (brief M11): confusion matrix of the engine against the human labels, then a
search over the thresholds (T_go, T_no, floor) for the setting that agrees best with people.

    python eval/verdict/tune.py              # matrix now, best thresholds, matrix after
    python eval/verdict/tune.py --write      # also write them to config/verdict.yaml (version+1)

Runs the M11 engine in-process on the frozen requests (requests.jsonl, from run_cases.py), so it
needs no services and no model calls. Weights are not searched: with ~30 labels there are far too
few to fit 18 weights without over-fitting. It also searches the evidence gate's minimum
sources (1-3) and platforms (1-2): M9 counts only cited evidence, and with a YC-heavy KB a strict
gate can turn most ideas into INSUFFICIENT EVIDENCE whatever the thresholds are.

Objective (guide 10.3): calling GO where a person said NO-GO is worse than missing a good idea,
so each such error costs GO_ON_NOGO_PENALTY on top of accuracy. A change is only worth making
when the objective improves by at least MIN_GAIN; ties keep the current values.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "verdict"))

from idea_schemas import Thresholds, load_verdict_config  # noqa: E402
from src.engine import decide  # noqa: E402

# the eval service's case helpers (its package is also called `src`, so load the file directly)
_spec = importlib.util.spec_from_file_location("eval_cases", ROOT / "services/eval/src/cases.py")
assert _spec and _spec.loader
cases_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cases_mod)
confusion, format_matrix = cases_mod.confusion, cases_mod.format_matrix
labelled, load, to_request = cases_mod.labelled, cases_mod.load, cases_mod.to_request

CONFIG = ROOT / "config" / "verdict.yaml"
SET = Path(__file__).resolve().parent / "labelled_set.yaml"
MIN_GAIN = 0.05
GO_ON_NOGO_PENALTY = 0.1  # per GO-on-NO-GO error, in accuracy points


def frange(a: float, b: float, step: float) -> list[float]:
    n = int(round((b - a) / step))
    return [round(a + i * step, 2) for i in range(n + 1)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    config = load_verdict_config(str(CONFIG))
    cases = labelled(load(SET))
    if not cases:
        print(
            f"no case in {SET.name} is both labelled and run: label it (GO | PIVOT | ...) "
            "and run it (run_cases.py run) first"
        )
        return 1
    reqs = [(c["label"], to_request(c)) for c in cases]

    def evaluate(th: Thresholds, sources: int, platforms: int) -> dict:
        gates = config.gates.model_copy(update={"min_sources": sources, "min_platforms": platforms})
        cfg = config.model_copy(update={"thresholds": th, "gates": gates})
        return confusion([(h, decide(r, cfg).verdict.value) for h, r in reqs])

    def objective(c: dict) -> tuple[float, float]:
        return ((c["accuracy"] or 0) - GO_ON_NOGO_PENALTY * c["go_on_nogo"], c["macro_f1"] or 0)

    g = config.gates
    now = evaluate(config.thresholds, g.min_sources, g.min_platforms)
    print(
        f"current thresholds {config.thresholds.model_dump()}, evidence gate "
        f"{g.min_sources} sources / {g.min_platforms} platforms\n{format_matrix(now)}\n"
    )

    best_th, best_gate, best = config.thresholds, (g.min_sources, g.min_platforms), now
    for sources in (1, 2, 3):
        for platforms in (1, 2):
            for t_go in frange(55, 85, 2.5):
                for t_no in frange(35, 65, 2.5):
                    if t_no >= t_go:
                        continue
                    for floor in frange(1.0, 2.5, 0.5):
                        th = Thresholds(T_go=t_go, T_no=t_no, floor=floor)
                        c = evaluate(th, sources, platforms)
                        if objective(c) > objective(best):
                            best_th, best_gate, best = th, (sources, platforms), c

    gain = objective(best)[0] - objective(now)[0]
    print(
        f"best thresholds {best_th.model_dump()}, evidence gate {best_gate[0]} sources / "
        f"{best_gate[1]} platforms (objective {gain:+.3f})\n{format_matrix(best)}"
    )
    if gain < MIN_GAIN:
        print(f"\ngain below {MIN_GAIN}: keep the current thresholds")
        return 0
    if args.write:
        text = CONFIG.read_text("utf-8")
        for key, val in (
            ("T_go", best_th.T_go),
            ("T_no", best_th.T_no),
            ("floor", best_th.floor),
            ("min_sources", best_gate[0]),
            ("min_platforms", best_gate[1]),
        ):
            text = re.sub(rf"(\n  {key}: )[0-9.]+", rf"\g<1>{val:g}", text, count=1)
        text = re.sub(
            r"version: verdict_config@v(\d+)",
            lambda m: f"version: verdict_config@v{int(m.group(1)) + 1}",
            text,
            count=1,
        )
        CONFIG.write_text(text, "utf-8")
        print(f"\nwrote {CONFIG.relative_to(ROOT)}; record both matrices in docs/ before merging")
    return 0


if __name__ == "__main__":
    sys.exit(main())

import unittest

from services.verdict.engine import (
    DIMENSIONS,
    Decision,
    GateFacts,
    Thresholds,
    evaluate,
    weighted_score,
)


PORTFOLIO_SCORES = {
    "demand_pain": 3.5,
    "competition": 2.0,
    "differentiation": 3.0,
    "feasibility": 4.0,
    "risk": 3.5,
    "learning": 4.5,
}
PORTFOLIO_WEIGHTS = {
    "demand_pain": 15,
    "competition": 15,
    "differentiation": 15,
    "feasibility": 25,
    "risk": 10,
    "learning": 20,
}
PASSING_FACTS = GateFacts(
    independent_sources=3,
    platforms=2,
    effort_fits_hours=True,
    risk_clear=True,
    duplicate_exists=False,
)


class WeightedScoreTests(unittest.TestCase):
    def test_reproduces_project_worked_example_score(self) -> None:
        # (52.5 + 30 + 45 + 100 + 35 + 90) / 5 = 70.5
        self.assertEqual(weighted_score(PORTFOLIO_SCORES, PORTFOLIO_WEIGHTS), 70.5)

    def test_requires_all_six_dimensions(self) -> None:
        with self.assertRaisesRegex(ValueError, "exactly six dimensions"):
            weighted_score(
                {name: PORTFOLIO_SCORES[name] for name in DIMENSIONS[:-1]},
                PORTFOLIO_WEIGHTS,
            )

    def test_rejects_out_of_range_score(self) -> None:
        scores = dict(PORTFOLIO_SCORES, competition=5.1)
        with self.assertRaisesRegex(ValueError, "between 0 and 5"):
            weighted_score(scores, PORTFOLIO_WEIGHTS)

    def test_rejects_non_finite_score(self) -> None:
        scores = dict(PORTFOLIO_SCORES, competition=float("nan"))
        with self.assertRaisesRegex(ValueError, "between 0 and 5"):
            weighted_score(scores, PORTFOLIO_WEIGHTS)

    def test_requires_weights_to_sum_to_100(self) -> None:
        weights = dict(PORTFOLIO_WEIGHTS, learning=19)
        with self.assertRaisesRegex(ValueError, "sum to 100"):
            weighted_score(PORTFOLIO_SCORES, weights)


class HardGateTests(unittest.TestCase):
    def test_evidence_gate_abstains_before_scoring(self) -> None:
        facts = GateFacts(2, 2, True, True, False)
        result = evaluate(facts, PORTFOLIO_SCORES, PORTFOLIO_WEIGHTS)
        self.assertEqual(result.verdict, "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(result.weighted_score)
        self.assertFalse(result.gates["evidence"].passed)

    def test_feasibility_gate_returns_no_go(self) -> None:
        facts = GateFacts(3, 2, False, True, False)
        result = evaluate(facts, PORTFOLIO_SCORES, PORTFOLIO_WEIGHTS)
        self.assertEqual(result.verdict, "NO-GO")
        self.assertFalse(result.gates["feasibility"].passed)

    def test_risk_gate_returns_no_go(self) -> None:
        facts = GateFacts(3, 2, True, False, False)
        result = evaluate(facts, PORTFOLIO_SCORES, PORTFOLIO_WEIGHTS)
        self.assertEqual(result.verdict, "NO-GO")
        self.assertFalse(result.gates["risk"].passed)

    def test_duplicate_fails_below_differentiation_exception(self) -> None:
        facts = GateFacts(3, 2, True, True, True)
        scores = dict(PORTFOLIO_SCORES, differentiation=2.99)
        result = evaluate(facts, scores, PORTFOLIO_WEIGHTS)
        self.assertEqual(result.verdict, "NO-GO")
        self.assertFalse(result.gates["duplicate"].passed)

    def test_duplicate_passes_at_differentiation_three(self) -> None:
        facts = GateFacts(3, 2, True, True, True)
        result = evaluate(facts, PORTFOLIO_SCORES, PORTFOLIO_WEIGHTS)
        self.assertTrue(result.gates["duplicate"].passed)


class ThresholdTests(unittest.TestCase):
    def test_worked_example_first_result_is_go_at_70_point_5(self) -> None:
        result: Decision = evaluate(PASSING_FACTS, PORTFOLIO_SCORES, PORTFOLIO_WEIGHTS)
        self.assertEqual(result.verdict, "GO")
        self.assertEqual(result.weighted_score, 70.5)

    def test_score_equal_to_t_go_is_go(self) -> None:
        scores = {name: 3.5 for name in DIMENSIONS}
        weights = {name: 100 / 6 for name in DIMENSIONS}
        result = evaluate(PASSING_FACTS, scores, weights)
        self.assertEqual(result.verdict, "GO")
        self.assertAlmostEqual(result.weighted_score, 70.0)

    def test_score_equal_to_t_no_is_pivot(self) -> None:
        scores = {name: 2.5 for name in DIMENSIONS}
        weights = {name: 100 / 6 for name in DIMENSIONS}
        result = evaluate(PASSING_FACTS, scores, weights)
        self.assertAlmostEqual(result.weighted_score, 50.0)
        self.assertEqual(result.verdict, "PIVOT")

    def test_score_below_t_no_is_no_go(self) -> None:
        scores = {name: 2.4 for name in DIMENSIONS}
        weights = {name: 100 / 6 for name in DIMENSIONS}
        result = evaluate(PASSING_FACTS, scores, weights)
        self.assertAlmostEqual(result.weighted_score, 48.0)
        self.assertEqual(result.verdict, "NO-GO")

    def test_floor_breach_yields_pivot_when_score_is_at_least_t_no(self) -> None:
        scores = dict(PORTFOLIO_SCORES, risk=1.0)
        result = evaluate(PASSING_FACTS, scores, PORTFOLIO_WEIGHTS)
        self.assertEqual(result.verdict, "PIVOT")
        self.assertEqual(result.weakest_dimension, "risk")

    def test_rejects_invalid_threshold_order(self) -> None:
        with self.assertRaisesRegex(ValueError, "T_no < T_go"):
            Thresholds(t_go=50, t_no=70)

    def test_rejects_non_finite_threshold(self) -> None:
        with self.assertRaisesRegex(ValueError, "finite numbers"):
            Thresholds(t_go=float("nan"))


if __name__ == "__main__":
    unittest.main()

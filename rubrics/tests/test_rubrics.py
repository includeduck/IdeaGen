from pathlib import Path

import yaml
from idea_schemas import Dimension, Rubric

ROOT = Path(__file__).resolve().parents[2]
FEATURES = {
    Dimension.DEMAND_PAIN: ["n_sources", "n_platforms", "complaint_count", "trend_growth"],
    Dimension.COMPETITION: ["n_competitors", "n_funded_competitors", "niche_saturation"],
    Dimension.DIFFERENTIATION: ["gap_count", "max_feature_overlap"],
    Dimension.FEASIBILITY: [
        "estimated_build_hours",
        "available_hours",
        "hours_margin",
        "skill_overlap",
    ],
    Dimension.RISK: ["risk_flags", "platform_dependency"],
    Dimension.LEARNING: ["skill_novelty", "interest_match"],
}


def test_each_dimension_has_a_complete_versioned_rubric() -> None:
    paths = sorted((ROOT / "rubrics").glob("*.yaml"))
    assert len(paths) == 6
    rubrics = [
        Rubric.model_validate(yaml.safe_load(path.read_text(encoding="utf-8"))) for path in paths
    ]
    assert {rubric.dimension for rubric in rubrics} == set(Dimension)
    for rubric in rubrics:
        assert rubric.version == 1
        assert set(rubric.anchors) == {0, 1, 2, 3, 4, 5}
        assert {example.expected["score"] for example in rubric.examples} == set(range(6))
        assert all(example.expected.get("evidence_ids") for example in rubric.examples)
        assert rubric.features == FEATURES[rubric.dimension]
        assert len({example.expected["evidence_ids"][0] for example in rubric.examples}) == 6

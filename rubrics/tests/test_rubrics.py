from pathlib import Path

import yaml
from idea_schemas import Dimension, Rubric

ROOT = Path(__file__).resolve().parents[2]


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

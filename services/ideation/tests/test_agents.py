"""M8 agents with recorded model replies: only evidence-backed ideas and objections survive."""

from __future__ import annotations

import json
from typing import Any

from idea_schemas.api.internal import LLMResponse
from idea_schemas.examples import EVIDENCE, PROFILE
from src import agents

GOOD_ID = EVIDENCE[0].evidence_id


def reply(obj: Any, ok: bool = True):
    def chat(messages, run_id):
        return LLMResponse(ok=ok, model="m", content=json.dumps(obj) if ok else "")

    return chat


def test_ideator_keeps_only_ideas_with_real_gap_evidence() -> None:
    chat = reply(
        {
            "ideas": [
                {"title": "A", "one_liner": "a", "gap_evidence_ids": [GOOD_ID, "card_fake#c0"]},
                {"title": "B", "one_liner": "b", "gap_evidence_ids": ["card_fake#c1"]},
                {"title": "", "one_liner": "c", "gap_evidence_ids": [GOOD_ID]},
            ]
        }
    )
    ideas, calls = agents.ideate(PROFILE, [], EVIDENCE, 4, None, chat)
    assert [i.title for i in ideas] == ["A"] and ideas[0].gap_evidence_ids == [GOOD_ID]
    assert len(calls) == 1


def test_gap_analyst_adds_cited_gaps_only() -> None:
    idea = agents.Idea(title="A", one_liner="a", gap_evidence_ids=[GOOD_ID])
    chat = reply(
        {
            "gaps": [
                {"gap": "export is slow", "evidence_id": GOOD_ID},
                {"gap": "invented", "evidence_id": "card_fake#c0"},
            ]
        }
    )
    out, _ = agents.analyse_gaps(idea, EVIDENCE, chat)
    assert out.details == f"export is slow [{GOOD_ID}]"
    out, _ = agents.analyse_gaps(idea, EVIDENCE, reply(["not", "a", "dict"]))
    assert out.details == ""


def test_skeptic_objections_must_cite_shown_evidence() -> None:
    chat = reply(
        {
            "objections": [
                {
                    "dimension": "competition",
                    "claim": "Anki exists",
                    "evidence_ids": [GOOD_ID],
                    "fatal": True,
                },
                {
                    "dimension": "demand_pain",
                    "claim": "nobody cares",
                    "evidence_ids": ["card_x#c0"],
                },
                {"dimension": "vibes", "claim": "bad", "evidence_ids": [GOOD_ID]},
            ]
        }
    )
    objs, _ = agents.object_to("idea", EVIDENCE, chat)
    assert len(objs) == 1 and objs[0].fatal and objs[0].dimension.value == "competition"


def test_model_unavailable_gives_nothing_not_an_error() -> None:
    ideas, _ = agents.ideate(PROFILE, [], EVIDENCE, 3, None, reply(None, ok=False))
    objs, _ = agents.object_to("idea", EVIDENCE, reply(None, ok=False))
    assert ideas == [] and objs == []

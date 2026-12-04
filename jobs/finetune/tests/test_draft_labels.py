"""Synthetic fixtures for the M10t label-drafting client; never dataset acceptance evidence."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import httpx
import pytest
from idea_schemas import Dimension, EvidenceItem
from idea_schemas.api.internal import ScoreRequest
from idea_schemas.finetune import TrainingExample

from jobs.finetune.draft_labels import (
    Candidate,
    draft,
    load_rubrics,
    load_snapshot,
    validate_candidate,
)
from jobs.finetune.review_labels import export_review, import_review

CARD = {
    "id": "card_abc123",
    "name": "Sample product",
    "summary": "A synthetic fixture product",
    "problem": "",
    "customer": "students",
    "niche_tags": ["education"],
    "stage": "unknown",
    "funding_usd": None,
    "source": "hackernews",
    "url": "https://news.ycombinator.com/item?id=123",
    "published_at": "2026-12-01",
    "fetched_at": "2026-12-01T00:00:00Z",
    "text": "Synthetic fixture only.",
}
CHUNK = {
    "evidence_id": "card_abc123#c0",
    "card_id": "card_abc123",
    "card_name": "Sample product",
    "quote": "Synthetic fixture evidence for testing.",
    "source": "hackernews",
    "url": CARD["url"],
    "niche_tags": ["education"],
    "published_at": "2026-12-01",
}


@pytest.fixture
def snapshots(tmp_path: Path) -> tuple[Path, Path]:
    cards = tmp_path / "cards.jsonl.gz"
    chunks = tmp_path / "chunks.jsonl.gz"
    with gzip.open(cards, "wt", encoding="utf-8") as stream:
        stream.write(json.dumps(CARD) + "\n")
    with gzip.open(chunks, "wt", encoding="utf-8") as stream:
        stream.write(json.dumps(CHUNK) + "\n")
    return cards, chunks


def candidate() -> Candidate:
    evidence = EvidenceItem(
        evidence_id="card_abc123#c0",
        card_id="card_abc123",
        quote=CHUNK["quote"],
        source="hackernews",
        url=CHUNK["url"],
        retrieved_at=CARD["fetched_at"],
    )
    rubric = load_rubrics(Path("rubrics"))[Dimension.DEMAND_PAIN]
    return Candidate(
        idea_id="idea_abc123",
        idea_card_id="card_abc123",
        request=ScoreRequest(
            dimension=Dimension.DEMAND_PAIN,
            rubric_version=rubric.tag,
            idea="Sample product\nSTUDENT: synthetic test profile",
            evidence=[evidence],
            features={feature: 0.0 for feature in rubric.features},
        ),
    )


def test_snapshot_join_validates_candidate_and_hashes(snapshots: tuple[Path, Path]) -> None:
    cards_path, chunks_path = snapshots
    cards, chunks, cards_hash, chunks_hash = load_snapshot(cards_path, chunks_path)
    assert len(cards) == 1 and len(chunks) == 1
    assert len(cards_hash) == 64 and len(chunks_hash) == 64
    validate_candidate(
        candidate(),
        cards=cards,
        chunks=chunks,
        rubrics=load_rubrics(Path("rubrics")),
    )


def test_candidate_with_unknown_evidence_is_rejected(snapshots: tuple[Path, Path]) -> None:
    cards_path, chunks_path = snapshots
    cards, chunks, _, _ = load_snapshot(cards_path, chunks_path)
    bad = candidate().model_copy(
        update={
            "request": candidate().request.model_copy(
                update={
                    "evidence": [
                        candidate()
                        .request.evidence[0]
                        .model_copy(update={"evidence_id": "card_abc123#c9"})
                    ]
                }
            )
        }
    )
    with pytest.raises(ValueError, match="absent from snapshot"):
        validate_candidate(
            bad,
            cards=cards,
            chunks=chunks,
            rubrics=load_rubrics(Path("rubrics")),
        )


def test_draft_uses_m5_schema_and_resumes_without_duplicate_call(
    snapshots: tuple[Path, Path], tmp_path: Path
) -> None:
    cards_path, chunks_path = snapshots
    cards, chunks, cards_hash, chunks_hash = load_snapshot(cards_path, chunks_path)
    rubric_map = load_rubrics(Path("rubrics"))
    request_file = tmp_path / "candidates.jsonl"
    request_file.write_text(candidate().model_dump_json() + "\n", encoding="utf-8")
    calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content)
        assert request.url.path == "/llm/chat"
        assert body["json_mode"] is True
        response = {
            "ok": True,
            "model": "fixture-model",
            "content": json.dumps(
                {
                    "score": 3,
                    "confidence": 0.7,
                    "evidence_ids": ["card_abc123#c0"],
                    "reason": "Synthetic unit fixture cites supplied evidence.",
                }
            ),
            "tokens_in": 20,
            "tokens_out": 10,
            "cost_usd": 0.001,
        }
        return httpx.Response(200, json=response, request=request)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    output = tmp_path / "drafted.jsonl"
    manifest = tmp_path / "drafted.manifest.jsonl"
    drafted = draft(
        request_file,
        output,
        manifest_path=manifest,
        cards=cards,
        chunks=chunks,
        cards_sha256=cards_hash,
        chunks_sha256=chunks_hash,
        rubrics=rubric_map,
        tools_url="http://m5.test",
        resume=False,
        client=client,
    )
    assert drafted == 1 and calls == 1
    row = TrainingExample.model_validate_json(output.read_text(encoding="utf-8"))
    assert row.hand_checked is False
    assert row.labelled_by == "AI:fixture-model"

    resumed = draft(
        request_file,
        output,
        manifest_path=manifest,
        cards=cards,
        chunks=chunks,
        cards_sha256=cards_hash,
        chunks_sha256=chunks_hash,
        rubrics=rubric_map,
        tools_url="http://m5.test",
        resume=True,
        client=client,
    )
    assert resumed == 0 and calls == 1
    client.close()


def test_human_review_export_import_marks_only_explicit_review(tmp_path: Path) -> None:
    row = TrainingExample.model_validate(
        {
            "idea_id": "idea_abc123",
            "dimension": "demand_pain",
            "hand_checked": False,
            "labelled_by": "AI:fixture-model",
            "messages": [
                {"role": "system", "content": "score"},
                {"role": "user", "content": "IDEA sample [card_abc123#c0]"},
                {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "score": 3,
                            "confidence": 0.7,
                            "evidence_ids": ["card_abc123#c0"],
                            "reason": "draft",
                        }
                    ),
                },
            ],
        }
    )
    draft_path = tmp_path / "draft.jsonl"
    manifest_path = tmp_path / "draft.manifest.jsonl"
    draft_path.write_text(row.model_dump_json() + "\n", encoding="utf-8")
    manifest_path.write_text(
        json.dumps(
            {
                "idea_id": row.idea_id,
                "dimension": row.dimension.value,
                "evidence": [{"evidence_id": "card_abc123#c0", "url": CHUNK["url"]}],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    review_path = tmp_path / "review.csv"
    assert export_review(draft_path, manifest_path, review_path) == 1
    import csv

    with review_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames
        assert headers is not None
        review = next(reader)
    review.update(
        {
            "reviewer": "Human Reviewer",
            "checked": "yes",
            "final_score": "4",
            "final_confidence": "0.9",
            "final_evidence_ids": "card_abc123#c0",
            "final_reason": "Reviewed synthetic evidence fixture.",
        }
    )
    with review_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        writer.writerow(review)
    reviewed_path = tmp_path / "reviewed.jsonl"
    _, count = import_review(draft_path, review_path, reviewed_path)
    reviewed = TrainingExample.model_validate_json(reviewed_path.read_text(encoding="utf-8"))
    assert count == 1
    assert reviewed.hand_checked is True
    assert reviewed.labelled_by == "Human Reviewer"


def _with_quote(quote: str) -> Candidate:
    c = candidate()
    ev = c.request.evidence[0].model_copy(update={"quote": quote})
    return c.model_copy(update={"request": c.request.model_copy(update={"evidence": [ev]})})


def test_quote_cut_short_by_search_is_accepted_but_edited_quote_is_not(
    snapshots: tuple[Path, Path],
) -> None:
    """M6 search returns quotes cut at 400 characters; the snapshot keeps the whole chunk."""
    cards_path, chunks_path = snapshots
    cards, chunks, _, _ = load_snapshot(cards_path, chunks_path)
    rubrics = load_rubrics(Path("rubrics"))
    full = str(CHUNK["quote"])
    validate_candidate(_with_quote(full[:20]), cards=cards, chunks=chunks, rubrics=rubrics)
    for bad in (full[:20] + "X", "", "Edited " + full):
        with pytest.raises(ValueError, match="differs from snapshot"):
            validate_candidate(_with_quote(bad), cards=cards, chunks=chunks, rubrics=rubrics)


def _run_with(
    snapshots: tuple[Path, Path], tmp_path: Path, replies: list[dict[str, object]]
) -> tuple[int, list[dict[str, object]], Path]:
    cards_path, chunks_path = snapshots
    cards, chunks, cards_hash, chunks_hash = load_snapshot(cards_path, chunks_path)
    request_file = tmp_path / "candidates.jsonl"
    request_file.write_text(candidate().model_dump_json() + "\n", encoding="utf-8")
    sent: list[dict[str, object]] = []
    it = iter(replies)

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=next(it), request=request)

    output = tmp_path / "drafted.jsonl"
    drafted = draft(
        request_file,
        output,
        manifest_path=tmp_path / "drafted.manifest.jsonl",
        cards=cards,
        chunks=chunks,
        cards_sha256=cards_hash,
        chunks_sha256=chunks_hash,
        rubrics=load_rubrics(Path("rubrics")),
        tools_url="http://m5.test",
        resume=False,
        client=httpx.Client(transport=httpx.MockTransport(respond)),
    )
    return drafted, sent, output


GOOD = json.dumps(
    {"score": 3, "confidence": 0.7, "evidence_ids": ["card_abc123#c0"], "reason": "Cites it."}
)
NO_IDS = json.dumps({"score": 3, "confidence": 0.7, "evidence_ids": [], "reason": "No ids."})


def test_invalid_twice_then_the_next_model_is_used(
    snapshots: tuple[Path, Path], tmp_path: Path
) -> None:
    replies: list[dict[str, object]] = [
        {"ok": True, "model": "lite", "content": NO_IDS},
        {"ok": True, "model": "lite", "content": NO_IDS},
        {"ok": True, "model": "stronger", "content": GOOD},
    ]
    _, sent, output = _run_with(snapshots, tmp_path, replies)
    assert [s["exclude_models"] for s in sent] == [[], [], ["lite"]]
    assert "rejected" in str(sent[1]["messages"])  # the retry spells out the error
    row = TrainingExample.model_validate_json(output.read_text(encoding="utf-8"))
    assert row.labelled_by == "AI:stronger" and row.hand_checked is False


def test_still_invalid_is_skipped_and_logged_not_kept(
    snapshots: tuple[Path, Path], tmp_path: Path
) -> None:
    replies: list[dict[str, object]] = [{"ok": True, "model": "lite", "content": NO_IDS}] * 3
    _, sent, output = _run_with(snapshots, tmp_path, replies)
    assert len(sent) == 3 and output.read_text(encoding="utf-8") == ""
    skipped = output.with_suffix(".skipped.jsonl").read_text(encoding="utf-8")
    assert "no evidence_ids cited" in skipped

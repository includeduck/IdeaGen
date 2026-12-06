"""Synthetic fixtures for the M10t model comparison; never evaluation evidence."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from jobs.finetune.compare_models import (
    Reply,
    Row,
    load_rows,
    m5_chat,
    metrics,
    openai_chat,
    run_model,
    score_row,
    summarise,
    summary_markdown,
)

SYSTEM = (
    "You score one dimension of a startup idea for a student: demand_pain (rubric demand_pain@v1)."
)
USER = (
    "IDEA:\nA synthetic idea\n\nFEATURES (computed from the knowledge base): none\n\n"
    "EVIDENCE:\n[card_abc#c0] (hackernews) quote mentioning card_zzz#c9 inside the text\n"
    "[card_def#c1] (reddit) another quote"
)


def reply(score: float, ids: list[str]) -> str:
    return json.dumps({"score": score, "confidence": 0.6, "evidence_ids": ids, "reason": "r"})


def write_rows(tmp_path: Path, golds: list[float]) -> Path:
    path = tmp_path / "evaluation.jsonl"
    lines = []
    for gold in golds:
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": USER},
            {"role": "assistant", "content": reply(gold, ["card_abc#c0"])},
        ]
        lines.append(json.dumps({"messages": messages}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_rows_take_only_ids_m10_supplied(tmp_path: Path) -> None:
    rows = load_rows(write_rows(tmp_path, [3, 1]))
    assert [r.gold for r in rows] == [3.0, 1.0]
    assert rows[0].allowed == {"card_abc#c0", "card_def#c1"}  # not the id inside a quote
    assert rows[0].dimension == "demand_pain" and len(rows[0].messages) == 2


def scripted(replies: list[Reply]) -> tuple[Any, list[list[str]]]:
    seen: list[list[str]] = []
    it = iter(replies)

    def chat(messages: list[dict[str, str]], exclude: list[str]) -> Reply:
        seen.append(exclude)
        return next(it)

    return chat, seen


def row() -> Row:
    return Row(0, "demand_pain", [], {"card_abc#c0"}, 3.0)


def test_valid_first_reply() -> None:
    chat, _ = scripted([Reply(True, reply(4, ["card_abc#c0"]), "m")])
    out = score_row(row(), chat, next_model=False)
    assert out["valid"] and out["first_valid"] and out["score"] == 4 and out["calls"] == 1
    assert out["first_cited"] == out["first_real"] == 1


def test_invented_id_is_retried_then_counted_as_not_real() -> None:
    chat, _ = scripted(
        [
            Reply(True, reply(4, ["card_abc#c0", "card_fake#c0"]), "m"),
            Reply(True, reply(2, ["card_abc#c0"]), "m"),
        ]
    )
    out = score_row(row(), chat, next_model=False)
    assert out["valid"] and not out["first_valid"] and out["score"] == 2
    assert out["first_json"] and out["first_cited"] == 2 and out["first_real"] == 1


def test_hosted_gets_m10s_next_model_try_local_does_not() -> None:
    bad = Reply(True, "not json", "lite", 0.001)
    good = Reply(True, reply(3, ["card_abc#c0"]), "stronger", 0.002)
    chat, seen = scripted([bad, bad, good])
    out = score_row(row(), chat, next_model=True)
    assert out["valid"] and out["model"] == "stronger" and seen == [[], [], ["lite"]]
    assert abs(out["cost_usd"] - 0.004) < 1e-9 and not out["first_json"]
    chat, _ = scripted([bad, bad])
    local = score_row(row(), chat, next_model=False)
    assert not local["valid"] and "no JSON" in local["why"] and local["calls"] == 2


def test_metrics_and_summary(tmp_path: Path) -> None:
    rows = load_rows(write_rows(tmp_path, [3, 1]))
    base = [
        score_row(
            rows[0], scripted([Reply(True, reply(3, ["card_abc#c0"]), "b")])[0], next_model=False
        ),
        score_row(
            rows[1], scripted([Reply(True, reply(1, ["card_abc#c0"]), "b")])[0], next_model=False
        ),
    ]
    tuned = [
        score_row(
            rows[0], scripted([Reply(True, reply(4, ["card_abc#c0"]), "t")])[0], next_model=False
        ),
        score_row(
            rows[1], scripted([Reply(True, reply(4, ["card_abc#c0"]), "t")])[0], next_model=False
        ),
    ]
    m = metrics(tuned)
    assert m["mae"] == 2.0 and m["within_one"] == 0.5 and m["valid_after_retries"] == 1.0
    summary = summarise(rows, {"base": base, "finetuned": tuned})
    assert summary["common"]["rows"] == 2
    assert summary["adverse_example"]["index"] == 1  # error 0 -> 3 is the worst
    text = summary_markdown(summary)
    assert "Where fine-tuning did not help" in text and "| MAE vs human score | 0.0 | 2.0 |" in text


def test_http_clients_and_resume(tmp_path: Path) -> None:
    calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content)
        if request.url.path == "/v1/chat/completions":
            assert body["temperature"] == 0 and body["response_format"]["type"] == "json_object"
            content = reply(3, ["card_abc#c0"])
            return httpx.Response(
                200, json={"model": "gguf", "choices": [{"message": {"content": content}}]}
            )
        assert request.url.path == "/llm/chat"
        return httpx.Response(
            200,
            json={
                "ok": True,
                "model": "lite",
                "content": reply(2, ["card_abc#c0"]),
                "cost_usd": 0.01,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    rows = load_rows(write_rows(tmp_path, [3, 1]))
    out = tmp_path / "out" / "local.jsonl"
    first = run_model("local", openai_chat("http://llama", client), rows, out, next_model=False)
    assert [r["score"] for r in first] == [3, 3] and calls == 2
    again = run_model("local", openai_chat("http://llama", client), rows, out, next_model=False)
    assert again == first and calls == 2  # resumed, no new calls
    hosted = run_model(
        "hosted", m5_chat("http://m5", client), rows, tmp_path / "h.jsonl", next_model=True
    )
    assert hosted[0]["cost_usd"] == 0.01 and hosted[0]["model"] == "lite"

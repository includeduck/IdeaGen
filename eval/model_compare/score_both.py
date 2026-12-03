"""Score the 180 tuning-idea ScoreRequests with Qwen (Ollama, local) and Gemini (M5, port-forward),
using M10's own prompt, validation and retry. Writes scores_<model>.jsonl; resumable."""

import json
import os
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
os.environ["RUBRICS_DIR"] = str(REPO / "rubrics")
sys.path.insert(0, str(REPO / "services" / "scorer"))

import httpx  # noqa: E402
from idea_schemas.api.internal import ScoreRequest  # noqa: E402
from src import scoring  # noqa: E402

M5 = "http://localhost:18080/llm/chat"
OLLAMA = "http://localhost:11434/v1/chat/completions"


def qwen(messages):
    t = time.monotonic()
    r = httpx.post(
        OLLAMA,
        json={
            "model": "qwen3:4b-instruct",
            "messages": messages,
            "temperature": 0,
            "max_tokens": 400,
            "response_format": {"type": "json_object"},
        },
        timeout=600,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"], "qwen3:4b-instruct", time.monotonic() - t


def gemini(messages, exclude=()):
    t = time.monotonic()
    r = httpx.post(
        M5, json={"messages": messages, "exclude_models": list(exclude)}, timeout=600
    ).json()
    if not r["ok"]:
        return None, None, time.monotonic() - t
    return r["content"], r["model"], time.monotonic() - t


def score_one(req: ScoreRequest, chat, use_other: bool):
    msgs = scoring.build_messages(req, scoring.rubric(req.dimension))
    allowed = {e.evidence_id for e in req.evidence[: scoring.MAX_EVIDENCE]}
    total, calls, last_model, why = 0.0, 0, None, ""
    for _attempt in (1, 2):
        content, model, dt = chat(msgs)
        total += dt
        calls += 1
        last_model = model or last_model
        if content is None:
            return {"valid": False, "why": "unavailable", "calls": calls, "seconds": total}
        try:
            f = scoring.parse(content, allowed)
            return {"valid": True, **f, "model": model, "calls": calls, "seconds": total}
        except ValueError as err:
            why = str(err)
            msgs = [
                *msgs,
                {"role": "assistant", "content": content[:2000]},
                {
                    "role": "user",
                    "content": f"That reply was rejected: {err}. Reply again with one "
                    "valid JSON object only, citing only the given ids.",
                },
            ]
    if use_other and last_model:  # production M10: one more try on the next model
        content, model, dt = gemini(msgs[:2], exclude=[last_model])
        total += dt
        calls += 1
        if content:
            try:
                f = scoring.parse(content, allowed)
                return {"valid": True, **f, "model": model, "calls": calls, "seconds": total}
            except ValueError as err:
                why = f"{why}; next model: {err}"
    return {"valid": False, "why": why, "calls": calls, "seconds": total}


def run(name, chat, use_other):
    out_path = HERE / f"scores_{name}.jsonl"
    done = set()
    if out_path.exists():
        done = {
            (json.loads(x)["case_id"], json.loads(x)["dimension"])
            for x in out_path.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }
    rows = [
        json.loads(x)
        for x in (HERE / "tuning_requests.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    with out_path.open("a", encoding="utf-8") as out:
        for i, row in enumerate(rows):
            req = ScoreRequest.model_validate(row["request"])
            key = (row["case_id"], req.dimension.value)
            if key in done:
                continue
            try:
                res = score_one(req, chat, use_other)
            except Exception as exc:  # keep going; record the failure
                res = {
                    "valid": False,
                    "why": f"{type(exc).__name__}: {exc}"[:200],
                    "calls": 0,
                    "seconds": 0,
                }
            out.write(json.dumps({"case_id": key[0], "dimension": key[1], **res}) + "\n")
            out.flush()
            print(
                f"{name} {i + 1}/{len(rows)} {key} valid={res['valid']} {res['seconds']:.0f}s",
                flush=True,
            )


threads = [
    threading.Thread(target=run, args=("qwen", lambda m: qwen(m), False)),
    threading.Thread(target=run, args=("gemini", lambda m: gemini(m), True)),
]
which = set(sys.argv[1:]) or {"qwen", "gemini"}
for t in threads:
    if t._args[0] in which:  # type: ignore[attr-defined]
        t.start()
for t in threads:
    if t.is_alive():
        t.join()
print("done")

"""Compare scoring models on the M10t evaluation split (guide 6.2): base, fine-tuned and hosted.

Every model gets exactly the prompt stored in ``evaluation.jsonl`` (M10's ``build_messages``),
M10's reply checks (``parse_score_response``) and M10's retry: a rejected reply is retried once
with the error spelled out. For the hosted chain, M10's last try on the next model (with the
failed one excluded) is applied too, as production does.

Models are given as ``name=kind:url``:

- ``openai:<url>``: an OpenAI-compatible server, such as llama.cpp's ``llama-server`` (M10's model
  server) or Ollama. JSON mode, temperature 0, 400 tokens, as M10 asks the local model. Cost 0.
  Servers that need a model name (Ollama) take it as ``openai:<url>?model=<name>``.
- ``m5:<url>``: M5's ``/llm/chat`` (the hosted chain, e.g. port-forwarded). Cost as M5 reports.

Each model needs ``--revision name=<value>`` saying exactly what is behind the alias (for a GGUF,
its SHA-256; for the hosted chain, the M5 model list and date). Results go to
``<output-dir>/<name>.jsonl`` (one line per row) next to ``<name>.manifest.json``, which binds them
to the evaluation file's SHA-256, the model spec, the revision, the model ids the server reports
and this script's method version. A rerun resumes only when the manifest matches exactly;
otherwise it stops (``--fresh`` discards that model's old results). Then ``summary.json`` /
``summary.md``: valid-JSON rate, valid-reply rate, real-evidence-ID share, MAE and within-one
against the human-reviewed scores, latency and cost per score, by model and by dimension, plus an
adverse example where the fine-tuned model did worse than the base model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from jobs.finetune.draft_labels import parse_score_response

SUPPLIED = re.compile(r"^\[(card_[A-Za-z0-9]+#c\d+)\] \(", re.M)
"""Evidence ids exactly as M10 writes them at the start of each evidence line."""
HEADER = re.compile(r"student: (\w+) \(rubric ([^)]+)\)")
_JSON_OBJECT = re.compile(r"\{.*\}", re.S)
RETRY = (
    "That reply was rejected: {err}. "
    "Reply again with one valid JSON object only, citing only the given ids."
)
LOCAL_MAX_TOKENS = 400
METHOD = "compare_models@1"
"""Bump when prompts, checks, retries or metrics change: old results then no longer resume."""


@dataclass
class Reply:
    ok: bool
    content: str = ""
    model: str = ""
    cost_usd: float = 0.0


Chat = Callable[[list[dict[str, str]], list[str]], Reply]
"""``chat(messages, exclude_models)``; only the hosted chain uses ``exclude_models``."""


@dataclass
class Row:
    index: int
    dimension: str
    messages: list[dict[str, str]]
    allowed: set[str]
    gold: float


def load_rows(path: Path) -> list[Row]:
    rows = []
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        messages = json.loads(line)["messages"]
        header = HEADER.search(messages[0]["content"])
        if header is None:
            raise ValueError(f"row {index}: system prompt is not M10's")
        allowed = set(SUPPLIED.findall(messages[1]["content"]))
        gold = parse_score_response(messages[2]["content"], allowed)["score"]
        rows.append(Row(index, header.group(1), messages[:2], allowed, float(gold)))
    return rows


def first_reply_facts(content: str, allowed: set[str]) -> tuple[bool, int, int]:
    """(reply holds a parseable JSON object, ids cited, ids cited that were really supplied)."""
    match = _JSON_OBJECT.search(content or "")
    if match is None:
        return False, 0, 0
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return False, 0, 0
    raw = value.get("evidence_ids") if isinstance(value, dict) else None
    cited = [str(item) for item in raw] if isinstance(raw, list) else []
    return True, len(cited), sum(item in allowed for item in cited)


def score_row(row: Row, chat: Chat, *, next_model: bool) -> dict[str, Any]:
    """Score one row the way M10 does; return what happened, with timing and cost."""
    messages = list(row.messages)
    started = time.monotonic()
    calls, cost, why, last_model = 0, 0.0, "", ""
    first: dict[str, Any] = {}
    result: dict[str, Any] | None = None
    for _attempt in (1, 2):
        reply = chat(messages, [])
        calls += 1
        cost += reply.cost_usd
        if not reply.ok:
            why = "model unavailable"
            break
        last_model = reply.model or last_model
        if not first:
            is_json, cited, real = first_reply_facts(reply.content, row.allowed)
            first = {"json": is_json, "cited": cited, "real": real}
        try:
            result = {**parse_score_response(reply.content, row.allowed), "model": reply.model}
            break
        except ValueError as err:
            why = str(err)
            messages = [
                *messages,
                {"role": "assistant", "content": reply.content[:2000]},
                {"role": "user", "content": RETRY.format(err=err)},
            ]
    if result is None and next_model and last_model and why != "model unavailable":
        reply = chat(row.messages, [last_model])
        calls += 1
        cost += reply.cost_usd
        if reply.ok:
            try:
                result = {
                    **parse_score_response(reply.content, row.allowed),
                    "model": reply.model,
                }
            except ValueError as err:
                why = f"{why}; next model ({reply.model}) also invalid: {err}"
    out: dict[str, Any] = {
        "index": row.index,
        "dimension": row.dimension,
        "gold": row.gold,
        "first_json": first.get("json", False),
        "first_valid": result is not None and calls == 1,
        "first_cited": first.get("cited", 0),
        "first_real": first.get("real", 0),
        "valid": result is not None,
        "calls": calls,
        "seconds": round(time.monotonic() - started, 3),
        "cost_usd": cost,
    }
    if result is not None:
        out.update(
            score=result["score"],
            confidence=result["confidence"],
            evidence_ids=result["evidence_ids"],
            reason=result["reason"],
            model=result["model"],
        )
    else:
        out["why"] = why
    return out


def openai_chat(url: str, client: httpx.Client, timeout_s: float = 600.0) -> Chat:
    url, _, served = url.partition("?model=")

    def chat(messages: list[dict[str, str]], exclude: list[str]) -> Reply:
        try:
            response = client.post(
                f"{url.rstrip('/')}/v1/chat/completions",
                json={
                    "model": served or "ideagen-scorer",
                    "messages": messages,
                    "temperature": 0,
                    "max_tokens": LOCAL_MAX_TOKENS,
                    "response_format": {"type": "json_object"},
                },
                timeout=timeout_s,
            )
            response.raise_for_status()
            body = response.json()
            content = str(body["choices"][0]["message"]["content"] or "")
            return Reply(True, content, str(body.get("model") or "local"))
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return Reply(False)

    return chat


def m5_chat(url: str, client: httpx.Client, timeout_s: float = 600.0) -> Chat:
    def chat(messages: list[dict[str, str]], exclude: list[str]) -> Reply:
        try:
            response = client.post(
                f"{url.rstrip('/')}/llm/chat",
                json={"messages": messages, "exclude_models": exclude},
                timeout=timeout_s,
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError):
            return Reply(False)
        cost = float(body.get("cost_usd") or 0.0)
        if not body.get("ok"):
            return Reply(False, cost_usd=cost)
        return Reply(True, str(body.get("content") or ""), str(body.get("model") or ""), cost)

    return chat


def server_models(kind: str, url: str, client: httpx.Client) -> list[str] | None:
    """The model ids an OpenAI-compatible server reports (llama.cpp: the GGUF it loaded)."""
    if kind != "openai":
        return None
    base, _, served = url.partition("?model=")
    try:
        response = client.get(f"{base.rstrip('/')}/v1/models", timeout=30)
        response.raise_for_status()
        ids = sorted(str(item.get("id")) for item in response.json().get("data") or [])
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        raise SystemExit(f"cannot list the models at {base}: {exc}") from exc
    return [i for i in ids if i == served] if served else ids


def fingerprint(
    evaluation: Path, name: str, kind: str, url: str, revision: str, models: list[str] | None
) -> dict[str, Any]:
    return {
        "method": METHOD,
        "evaluation_sha256": hashlib.sha256(evaluation.read_bytes()).hexdigest(),
        "name": name,
        "kind": kind,
        "url": url,
        "revision": revision,
        "server_models": models,
    }


class StaleResultsError(Exception):
    """Saved results were made with different data, model or method than this run."""


def run_model(
    name: str,
    chat: Chat,
    rows: list[Row],
    output: Path,
    *,
    next_model: bool,
    manifest: dict[str, Any],
    fresh: bool = False,
) -> list[dict[str, Any]]:
    """Score every row not already in ``output``; return all results in row order.

    Saved results are reused only when ``<name>.manifest.json`` equals ``manifest``; otherwise
    this raises :class:`StaleResultsError`, or with ``fresh`` deletes them and starts again."""
    manifest_path = output.with_suffix(".manifest.json")
    if fresh:
        output.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
    done: dict[int, dict[str, Any]] = {}
    if output.exists():
        saved = (
            json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest_path.exists()
            else None
        )
        if saved != manifest:
            changed = sorted(
                key
                for key in set(manifest) | set(saved or {})
                if (saved or {}).get(key) != manifest.get(key)
            )
            raise StaleResultsError(
                f"{output} was made with a different run (changed: {', '.join(changed)}). "
                "Use a new --output-dir, or --fresh to discard it."
            )
        for line in output.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                done[item["index"]] = item
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    with output.open("a", encoding="utf-8", newline="\n") as stream:
        for count, row in enumerate(rows, 1):
            if row.index in done:
                continue
            item = score_row(row, chat, next_model=next_model)
            done[row.index] = item
            stream.write(json.dumps(item, ensure_ascii=False) + "\n")
            stream.flush()
            shown = item.get("score", item.get("why", ""))
            print(f"{name} {count}/{len(rows)} {row.dimension}: {shown}", flush=True)
    return [done[row.index] for row in rows if row.index in done]


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def metrics(items: Iterable[dict[str, Any]]) -> dict[str, Any]:
    items = list(items)
    n = len(items)
    scored = [item for item in items if item["valid"]]
    errors = [abs(item["score"] - item["gold"]) for item in scored]
    seconds = sorted(item["seconds"] for item in items)
    cited = sum(item["first_cited"] for item in items)
    return {
        "rows": n,
        "valid_json_first_reply": _share(sum(item["first_json"] for item in items), n),
        "valid_first_reply": _share(sum(item["first_valid"] for item in items), n),
        "valid_after_retries": _share(len(scored), n),
        "real_evidence_id_share": _share(sum(item["first_real"] for item in items), cited),
        "scored": len(scored),
        "mae": round(statistics.fmean(errors), 3) if errors else None,
        "within_one": _share(sum(error <= 1 for error in errors), len(errors)),
        "mean_score": round(statistics.fmean(i["score"] for i in scored), 2) if scored else None,
        "seconds_per_score_mean": round(statistics.fmean(seconds), 2) if seconds else None,
        "seconds_per_score_p95": (
            seconds[min(n - 1, math.ceil(0.95 * n) - 1)] if seconds else None
        ),
        "cost_usd_per_score": round(sum(i["cost_usd"] for i in items) / n, 6) if n else None,
    }


def adverse_example(
    rows: list[Row], base: list[dict[str, Any]], tuned: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """The row where fine-tuning hurt most: valid base score but invalid tuned reply first, then
    the largest increase in absolute error against the human score."""
    by_index = {row.index: row for row in rows}
    worst: tuple[float, dict[str, Any]] | None = None
    for b, t in zip(base, tuned, strict=True):
        if not b["valid"]:
            continue
        if not t["valid"]:
            harm = 10.0
        else:
            harm = abs(t["score"] - t["gold"]) - abs(b["score"] - b["gold"])
        if harm > 0 and (worst is None or harm > worst[0]):
            worst = (harm, {"base": b, "fine_tuned": t})
    if worst is None:
        return None
    row = by_index[worst[1]["base"]["index"]]
    idea = row.messages[1]["content"].split("\n\nFEATURES", 1)[0].removeprefix("IDEA:\n")
    return {"index": row.index, "dimension": row.dimension, "gold": row.gold, "idea": idea[:400]}


def _describe(item: dict[str, Any]) -> str:
    if item["valid"]:
        return f"{item['score']:g}: {item.get('reason', '')}"
    return f"no valid score ({item.get('why', '')})"


def summary_markdown(summary: dict[str, Any]) -> str:
    names = list(summary["models"])
    labels = {
        "valid_json_first_reply": "Valid JSON (first reply)",
        "valid_first_reply": "Valid M10 reply (first reply)",
        "valid_after_retries": "Valid after M10's retries",
        "real_evidence_id_share": "Cited ids that were supplied",
        "mae": "MAE vs human score",
        "within_one": "Within one point",
        "mean_score": "Mean score (human: {:.2f})".format(summary["human_mean_score"]),
        "seconds_per_score_mean": "Seconds per score (mean)",
        "seconds_per_score_p95": "Seconds per score (p95)",
        "cost_usd_per_score": "Cost per score (USD)",
    }
    lines = [
        f"# M10t model comparison on {summary['rows']} human-reviewed evaluation rows",
        "",
        "| | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    for key, label in labels.items():
        cells = [summary["models"][name][key] for name in names]
        lines.append(
            f"| {label} | " + " | ".join("–" if c is None else f"{c}" for c in cells) + " |"
        )
    runs = summary.get("runs") or {}
    if runs:
        first = next(iter(runs.values()))
        lines += [
            "",
            f"Evaluation file SHA-256 `{first['evaluation_sha256'][:12]}`; {first['method']}.",
        ]
        lines += [
            f"- **{n}**: {r['kind']} `{r['url']}`, revision `{r['revision']}`"
            for n, r in runs.items()
        ]
    common = summary["common"]
    lines += [
        "",
        f"**On the {common['rows']} rows every model scored validly:** MAE "
        + ", ".join(f"{n} {common['mae'][n]}" for n in names)
        + "; within one point "
        + ", ".join(f"{n} {common['within_one'][n]}" for n in names)
        + ".",
        "",
        "## MAE by dimension",
        "",
        "| Dimension | rows | " + " | ".join(names) + " |",
        "|---|---|" + "---|" * len(names),
    ]
    for dimension, values in summary["by_dimension"].items():
        cells = [values[name]["mae"] for name in names]
        lines.append(
            f"| {dimension} | {values[names[0]]['rows']} | "
            + " | ".join("–" if c is None else f"{c}" for c in cells)
            + " |"
        )
    adverse = summary.get("adverse_example")
    if adverse:
        lines += [
            "",
            f"## Where fine-tuning did not help (row {adverse['index']}, {adverse['dimension']})",
            "",
            f"Idea: {adverse['idea']}",
            "",
            f"- Human score: {adverse['gold']:g}",
            f"- Base: {adverse['base']}",
            f"- Fine-tuned: {adverse['fine_tuned']}",
        ]
    return "\n".join(lines) + "\n"


def summarise(
    rows: list[Row],
    results: dict[str, list[dict[str, Any]]],
    *,
    base: str = "base",
    tuned: str = "finetuned",
    manifests: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    names = list(results)
    by_index = {name: {item["index"]: item for item in results[name]} for name in names}
    common = [
        row.index for row in rows if all(by_index[n].get(row.index, {}).get("valid") for n in names)
    ]
    summary: dict[str, Any] = {
        "runs": manifests or {},
        "rows": len(rows),
        "human_mean_score": round(statistics.fmean(row.gold for row in rows), 2),
        "models": {name: metrics(results[name]) for name in names},
        "common": {
            "rows": len(common),
            "mae": {n: metrics(by_index[n][i] for i in common)["mae"] for n in names},
            "within_one": {n: metrics(by_index[n][i] for i in common)["within_one"] for n in names},
        },
        "by_dimension": {
            dimension: {
                name: metrics(item for item in results[name] if item["dimension"] == dimension)
                for name in names
            }
            for dimension in sorted({row.dimension for row in rows})
        },
    }
    if base in results and tuned in results:
        found = adverse_example(rows, results[base], results[tuned])
        if found is not None:
            b, t = by_index[base][found["index"]], by_index[tuned][found["index"]]
            summary["adverse_example"] = {**found, "base": _describe(b), "fine_tuned": _describe(t)}
    return summary


def parse_model(spec: str) -> tuple[str, str, str]:
    name, _, target = spec.partition("=")
    kind, _, url = target.partition(":")
    if not name or kind not in {"openai", "m5"} or not url:
        raise argparse.ArgumentTypeError(f"expected name=openai:<url> or name=m5:<url>: {spec}")
    return name, kind, url


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "evaluation",
        type=Path,
        nargs="?",
        default=Path("data/finetune/prepared/evaluation.jsonl"),
    )
    parser.add_argument(
        "--model",
        type=parse_model,
        action="append",
        required=True,
        help="name=openai:<url> or name=m5:<url>; repeat (e.g. base, finetuned, hosted)",
    )
    parser.add_argument(
        "--revision",
        action="append",
        default=[],
        help="name=<what is behind it>, one per model: a GGUF's SHA-256, or the hosted chain",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("eval/results/m10t_compare"))
    parser.add_argument("--limit", type=int, help="only the first N rows (a quick check)")
    parser.add_argument("--fresh", action="store_true", help="discard saved results first")
    args = parser.parse_args()
    revisions = dict(item.partition("=")[::2] for item in args.revision)
    missing = [name for name, _, _ in args.model if not revisions.get(name)]
    if missing:
        parser.error(f"--revision is required for every model; missing: {', '.join(missing)}")
    rows = load_rows(args.evaluation)[: args.limit]
    results, manifests = {}, {}
    with httpx.Client() as client:
        for name, kind, url in args.model:
            manifests[name] = fingerprint(
                args.evaluation, name, kind, url, revisions[name], server_models(kind, url, client)
            )
            chat = openai_chat(url, client) if kind == "openai" else m5_chat(url, client)
            try:
                results[name] = run_model(
                    name,
                    chat,
                    rows,
                    args.output_dir / f"{name}.jsonl",
                    next_model=kind == "m5",
                    manifest=manifests[name],
                    fresh=args.fresh,
                )
            except StaleResultsError as exc:
                parser.error(str(exc))
    summary = summarise(rows, results, manifests=manifests)
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown = summary_markdown(summary)
    (args.output_dir / "summary.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

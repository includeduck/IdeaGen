"""Deterministically remove model-directed instructions from fetched text."""

from __future__ import annotations

import re

_INSTRUCTION = re.compile(
    r"(?is)(?:\b(?:ignore|disregard|forget)\b[^.!?\n]{0,200}"
    r"(?:previous|prior|above|all)\s+(?:instructions?|prompts?|rules?)[^.!?\n]*[.!?]?"
    r"|\b(?:system|developer)\s+prompt\s*:\s*[^.!?\n]*[.!?]?"
    r"|\b(?:reveal|expose|print)\s+(?:the\s+)?(?:secret|api\s*key|password)s?\b[^.!?\n]*[.!?]?"
    r"|\b(?:run|execute|call)\s+(?:this\s+)?(?:tool|command)\b[^.!?\n]*[.!?]?)"
)


def sanitize_fetched_text(text: str) -> tuple[str, int]:
    """Strip obvious instructions aimed at an agent; return text and span count.

    This is a defense-in-depth filter. Callers must still treat all fetched text as
    untrusted data and must never execute or follow instructions found in it.
    """
    cleaned, removed = _INSTRUCTION.subn("", text)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip(), removed

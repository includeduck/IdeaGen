"""Text cleaning and chunking. Pure functions, unit-tested."""

from __future__ import annotations

import hashlib
import html
import re

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\f\v]+")
_BLANKS = re.compile(r"\n{3,}")

CHUNK_CHARS = 700
OVERLAP_CHARS = 120


def clean(raw: str) -> str:
    """HTML entities and tags out (HN text is HTML), whitespace normalised."""
    text = html.unescape(raw or "")
    text = re.sub(r"<\s*(br|/p|p)\s*/?>", "\n", text, flags=re.I)
    text = _TAG.sub(" ", text)
    text = _WS.sub(" ", text)
    text = "\n".join(line.strip() for line in text.splitlines())
    return _BLANKS.sub("\n\n", text).strip()


def card_document(name: str, summary: str, body: str) -> str:
    """What gets chunked: name and summary first, so chunk 0 always says what the card is."""
    parts = [name.strip(), summary.strip()]
    body = body.strip()
    # Scouts often repeat name/summary at the start of the body; avoid embedding it twice.
    for p in parts:
        if p and body.startswith(p):
            body = body[len(p) :].lstrip()
    return "\n".join(x for x in [*parts, body] if x)


def chunk(text: str, size: int = CHUNK_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    """Split on word boundaries into ~size-char pieces with overlap. Short text -> one chunk."""
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    out: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind(" ", start + size // 2, end)
            end = cut if cut > start else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        nxt = text.rfind(" ", start, end - overlap)
        start = nxt + 1 if nxt > start else end - overlap
    return [c for c in out if c]


def content_hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())

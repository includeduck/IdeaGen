"""M7 Niche and Trend Analyst: cluster cards into named niches, build monthly series, label
trends and find gaps. Pure computation over KB rows (numpy only), unit-tested.

- Niches: k-means (k-means++ init, fixed seed) on each card's first-chunk embedding.
- Names: the most distinctive terms of the cluster (class TF-IDF over names and summaries).
- Monthly series: launches (GitHub created, YC batch month) and mentions (Hacker News posts).
- Trend: slope of a least-squares line over the last 12 months of launches, relative to the
  niche's mean; rising > +0.10, falling < -0.10; "saturated" when a niche is large, mostly
  YC-funded products and not rising.
- Gaps: niches where complaint/pain mentions are high relative to existing products.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import numpy as np

STOP = set(
    """a an the and or of for to in on with by from at as is are be your you our we it its
this that these those how what why who new into via using use app apps tool tools platform software
open source based build make get more all any can will just one first best data ai show hn ask
github com www http https yc company startup startups inc labs api""".split()
)
COMPLAINT = re.compile(
    r"\b(slow|hate|pain|frustrat\w*|waste\w*|struggl\w*|annoy\w*|expensive|broken|tedious|"
    r"manual(ly)?|can'?t|wish|problem)\b",
    re.I,
)
BATCH = re.compile(r"^(Winter|Spring|Summer|Fall)\s+(\d{4})$")
SEASON_MONTH = {"Winter": 1, "Spring": 4, "Summer": 6, "Fall": 9}


@dataclass
class Card:
    id: str
    source: str
    name: str
    summary: str
    tags: list[str]
    published: date | None
    vec: np.ndarray
    first_chunk: str = ""


@dataclass
class Niche:
    id: int
    name: str
    terms: list[str]
    card_ids: list[str]
    size: int
    trend_slope: float
    trend: str
    funded_share: float
    complaint_count: int
    product_count: int
    series: dict[str, dict[str, int]] = field(default_factory=dict)
    gap_score: float = 0.0
    gap_evidence: list[str] = field(default_factory=list)


def card_month(c: Card) -> str | None:
    if c.published:
        return f"{c.published.year:04d}-{c.published.month:02d}"
    for t in c.tags:
        m = BATCH.match(t)
        if m:
            return f"{int(m.group(2)):04d}-{SEASON_MONTH[m.group(1)]:02d}"
    return None


def kmeans(x: np.ndarray, k: int, seed: int = 7, iters: int = 50) -> np.ndarray:
    """Cosine k-means with k-means++ seeding. Returns a label per row."""
    rng = np.random.default_rng(seed)
    x = x / np.linalg.norm(x, axis=1, keepdims=True)
    centers = [x[rng.integers(len(x))]]
    for _ in range(1, k):
        d = 1 - np.max(x @ np.array(centers).T, axis=1)
        d = np.clip(d, 0, None) ** 2
        centers.append(
            x[rng.choice(len(x), p=d / d.sum())] if d.sum() > 0 else x[rng.integers(len(x))]
        )
    c = np.array(centers)
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        new = np.argmax(x @ c.T, axis=1)
        if np.array_equal(new, labels) and _ > 0:
            break
        labels = new
        for j in range(k):
            members = x[labels == j]
            if len(members):
                m = members.mean(axis=0)
                c[j] = m / (np.linalg.norm(m) or 1)
    return labels


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z0-9+-]{2,}", text.lower()) if w not in STOP]


def name_clusters(cards: list[Card], labels: np.ndarray, top: int = 3) -> dict[int, list[str]]:
    """Class TF-IDF: terms frequent in the cluster and rare across clusters."""
    per: dict[int, Counter[str]] = {}
    for c, lab in zip(cards, labels, strict=True):
        per.setdefault(int(lab), Counter()).update(set(_words(f"{c.name} {c.summary}")))
    n = len(per)
    df: Counter[str] = Counter()
    for cnt in per.values():
        df.update(cnt.keys())
    out = {}
    for lab, cnt in per.items():
        total = sum(cnt.values()) or 1
        scored = {w: (f / total) * math.log(1 + n / df[w]) for w, f in cnt.items() if f >= 2}
        out[lab] = [w for w, _ in sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:top]]
    return out


def slope(values: list[int]) -> float:
    """Least-squares slope per month, divided by the mean (relative growth per month)."""
    if len(values) < 3 or sum(values) == 0:
        return 0.0
    xs = np.arange(len(values), dtype=float)
    ys = np.array(values, dtype=float)
    b = np.polyfit(xs, ys, 1)[0]
    return round(float(b / max(ys.mean(), 1e-9)), 3)


def last_months(today: date, n: int) -> list[str]:
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def build(cards: list[Card], today: date, k: int | None = None) -> list[Niche]:
    if not cards:
        return []
    k = k or max(4, min(40, int(math.sqrt(len(cards) / 2))))
    labels = kmeans(np.stack([c.vec for c in cards]), k)
    names = name_clusters(cards, labels)
    window = last_months(today, 12)
    niches = []
    for lab in sorted(set(int(x) for x in labels)):
        members = [c for c, x in zip(cards, labels, strict=True) if int(x) == lab]
        series: dict[str, dict[str, int]] = {}
        for c in members:
            mon = card_month(c)
            if mon:
                kind = "mentions" if c.source == "hackernews" else "launches"
                series.setdefault(mon, {"launches": 0, "mentions": 0})[kind] += 1
        trend_slope = slope([series.get(mo, {}).get("launches", 0) for mo in window])
        products = [c for c in members if c.source in ("yc", "github")]
        funded = sum(c.source == "yc" for c in members) / len(members)
        complaints = [
            c
            for c in members
            if COMPLAINT.search(f"{c.summary} {c.first_chunk}") and c.source == "hackernews"
        ]
        if trend_slope > 0.10:
            trend = "rising"
        elif len(members) >= 60 and funded >= 0.6:
            trend = "saturated"
        elif trend_slope < -0.10:
            trend = "falling"
        else:
            trend = "flat"
        terms = names.get(lab, [])
        niches.append(
            Niche(
                id=lab,
                name=" / ".join(terms) or f"niche {lab}",
                terms=terms,
                card_ids=[c.id for c in members],
                size=len(members),
                trend_slope=trend_slope,
                trend=trend,
                funded_share=round(funded, 2),
                complaint_count=len(complaints),
                product_count=len(products),
                series=dict(sorted(series.items())),
                gap_score=round(len(complaints) / (len(products) + 1), 3),
                gap_evidence=[f"{c.id}#c0" for c in complaints[:5]],
            )
        )
    return sorted(niches, key=lambda n: -n.size)


def gaps(niches: list[Niche], top: int = 10) -> list[Niche]:
    """Niches with pain evidence and few products, best first; needs >= 2 complaints."""
    cand = [n for n in niches if n.complaint_count >= 2]
    return sorted(cand, key=lambda n: (-n.gap_score, -n.complaint_count, n.id))[:top]

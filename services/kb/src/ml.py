"""Embedding and reranking models (fastembed, ONNX on CPU). Loaded once, lazily.

The container image downloads both models at build time (FASTEMBED_CACHE_PATH), so pods never
need internet access: under the NetworkPolicy only M5 may reach the internet.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Sequence
from functools import lru_cache

from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder

EMBED_MODEL = os.environ.get("KB_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
RERANK_MODEL = os.environ.get("KB_RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
THREADS = int(os.environ.get("KB_MODEL_THREADS", "2"))
_INFER = threading.BoundedSemaphore(int(os.environ.get("KB_MODEL_CONCURRENCY", "1")))
"""ONNX inference allocates working memory per call; three parallel searches (embed + rerank of
30 chunks each) went past the pod's memory limit and got it OOMKilled. Queries take ~100-300 ms,
so running them one at a time costs little and keeps peak memory flat."""
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
"""bge models embed queries with this instruction; passages are embedded as-is."""


@lru_cache(maxsize=1)
def embedder() -> TextEmbedding:
    return TextEmbedding(
        EMBED_MODEL, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"), threads=THREADS
    )


@lru_cache(maxsize=1)
def reranker() -> TextCrossEncoder:
    return TextCrossEncoder(
        RERANK_MODEL, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"), threads=THREADS
    )


def embed_passages(texts: Sequence[str]) -> list[list[float]]:
    return [v.tolist() for v in embedder().embed(list(texts), batch_size=64)]


def embed_query(text: str) -> list[float]:
    with _INFER:
        return next(iter(embedder().embed([QUERY_PREFIX + text]))).tolist()


RERANK_BATCH = int(os.environ.get("KB_RERANK_BATCH", "8"))
"""Pairs per cross-encoder batch. onnxruntime's arena grows to the largest batch it has seen and
keeps it: one batch of 30 long chunks took the pod past its 1Gi limit (OOMKilled during the
retrieval eval); batches of 8 give the same scores in bounded memory."""


def rerank(query: str, docs: Sequence[str]) -> list[float]:
    with _INFER:
        return [float(s) for s in reranker().rerank(query, list(docs), batch_size=RERANK_BATCH)]

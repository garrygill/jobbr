"""Semantic embeddings: BGE / Sentence-Transformers via Ollama, optional in-process sentence-transformers,
and a dependency-free hashing fallback so matching always works."""
from __future__ import annotations

import hashlib
import math

from .llm import LLM, OllamaError
from .text import STOP, tokens

HASH_DIM = 384
EMBED_BATCH = 16
_st_model = None


def _hash_embed(text: str) -> list[float]:
    vec = [0.0] * HASH_DIM
    toks = [t for t in tokens(text) if t not in STOP]
    grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for g in grams:
        h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
        vec[h % HASH_DIM] += 1.0 if (h >> 63) & 1 else -1.0
    n = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / n for v in vec]


def _sentence_transformers(texts: list[str]) -> list[list[float]] | None:
    global _st_model
    try:
        if _st_model is None:
            from sentence_transformers import SentenceTransformer  # optional extra

            _st_model = SentenceTransformer("BAAI/bge-small-en-v1.5")
        return [list(map(float, v)) for v in _st_model.encode(texts, normalize_embeddings=True)]
    except Exception:
        return None


def embed(texts: list[str], llm: LLM | None = None) -> tuple[list[list[float]], str]:
    """Returns (vectors, engine). Vectors from different engines must not be compared — callers store `engine`."""
    texts = [(t or "")[:6000] for t in texts]
    llm = llm or LLM()
    model = llm.models.get("embed")
    if model and llm.ollama.status()["running"] and llm.ollama.has(model):
        try:
            # Small batches: one request for hundreds of long postings outlasts the timeout on a CPU-only machine,
            # and a silent fall back to hashing would make every semantic score meaningless.
            vecs: list[list[float]] = []
            for i in range(0, len(texts), EMBED_BATCH):
                vecs.extend(llm.ollama.embed(model, texts[i:i + EMBED_BATCH]))
            return vecs, f"ollama:{model}"
        except OllamaError:
            pass
    st = _sentence_transformers(texts) if _st_model is not None or _st_importable() else None
    if st:
        return st, "st:bge-small-en-v1.5"
    return [_hash_embed(t) for t in texts], "hash-384"


_st_checked: bool | None = None


def _st_importable() -> bool:
    global _st_checked
    if _st_checked is None:
        import importlib.util

        _st_checked = importlib.util.find_spec("sentence_transformers") is not None
    return _st_checked


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0

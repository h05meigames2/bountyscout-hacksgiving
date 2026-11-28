"""Deterministic local embeddings.

A hashed bag-of-words embedding (384 dims, signed hashing trick, title tokens
weighted double). It needs no API key and behaves identically in mock mode,
local mode, and inside a Sprite — which is what makes BountyScout's memory
dedupe testable offline. On a real deployment the same vectors are stored in
Pinecone; Pinecone's hosted inference (available through the Sprites Pinecone
connector) can replace this function without changing the memory interface.
"""
from __future__ import annotations

import hashlib
import math
import re

DIM = 384
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-]{1,}")


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def embed(text: str, title: str = "") -> list[float]:
    vec = [0.0] * DIM
    for tok in _tokens(text):
        _add(vec, tok, 1.0)
    for tok in _tokens(title):  # title terms count double
        _add(vec, tok, 1.0)
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _add(vec: list[float], token: str, weight: float) -> None:
    h = hashlib.md5(token.encode("utf-8")).digest()
    idx = int.from_bytes(h[:4], "little") % DIM
    sign = 1.0 if h[4] % 2 == 0 else -1.0
    vec[idx] += sign * weight


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    return sum(x * y for x, y in zip(a, b))  # both vectors are L2-normalized

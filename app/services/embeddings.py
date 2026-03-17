"""Embedding service for semantic skill discovery.

Strategy:
  1. Try OpenAI embedding API (configurable model via EMBEDDING_MODEL env var)
  2. If unavailable, fall back to TF-IDF keyword similarity (pure Python, zero deps)
"""

import json
import logging
import math
import os
import re
from collections import Counter
from typing import Optional

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

# ---------- OpenAI Embedding ----------

_embedding_available: Optional[bool] = None


def get_embedding(text: str) -> Optional[list[float]]:
    """Get embedding vector using OpenAI API. Returns None if unavailable."""
    global _embedding_available
    if _embedding_available is False:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(timeout=30.0, max_retries=1)
        response = client.embeddings.create(model=EMBEDDING_MODEL, input=text)
        _embedding_available = True
        return response.data[0].embedding
    except Exception as e:
        logger.warning("Embedding API unavailable (%s), using TF-IDF fallback.", e)
        _embedding_available = False
        return None


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Pure Python cosine similarity between two vectors."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


# ---------- TF-IDF Fallback ----------

def _tokenize(text: str) -> list[str]:
    """Simple tokenizer: lowercase, split on non-alphanumeric, filter short tokens."""
    return [t for t in re.split(r"[^a-z0-9\u4e00-\u9fff]+", text.lower()) if len(t) >= 2]


def _tf(tokens: list[str]) -> dict[str, float]:
    counts = Counter(tokens)
    total = len(tokens)
    return {t: c / total for t, c in counts.items()} if total > 0 else {}


def tfidf_similarity(query: str, document: str) -> float:
    """Compute a simple TF-based cosine similarity between query and document."""
    q_tokens = _tokenize(query)
    d_tokens = _tokenize(document)
    if not q_tokens or not d_tokens:
        return 0.0

    q_tf = _tf(q_tokens)
    d_tf = _tf(d_tokens)

    all_terms = set(q_tf) | set(d_tf)
    dot = sum(q_tf.get(t, 0) * d_tf.get(t, 0) for t in all_terms)
    norm_q = math.sqrt(sum(v * v for v in q_tf.values()))
    norm_d = math.sqrt(sum(v * v for v in d_tf.values()))
    if norm_q == 0 or norm_d == 0:
        return 0.0
    return dot / (norm_q * norm_d)


# ---------- Shared ----------

def build_skill_text(name: str, description: str, tags: list[str]) -> str:
    """Build a text representation from skill metadata."""
    parts = [f"Skill: {name}", f"Description: {description}"]
    if tags:
        parts.append(f"Tags: {', '.join(tags)}")
    return " | ".join(parts)


def is_embedding_available() -> bool:
    """Check if embedding API has been confirmed available."""
    return _embedding_available is True

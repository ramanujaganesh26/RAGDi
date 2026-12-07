"""Cross-encoder reranking with deterministic lexical-overlap fallback."""

from __future__ import annotations

import re
from typing import Protocol

from ragdi.core.config import get_settings
from ragdi.observability.logging import get_logger
from ragdi.rag.retrieval.retriever import RetrievedCandidate

logger = get_logger(__name__)
_WORD_RE = re.compile(r"[a-z0-9]+")


class Reranker(Protocol):
    def rerank(
        self, query: str, candidates: list[RetrievedCandidate], *, top_k: int = 8
    ) -> list[RetrievedCandidate]: ...


class CrossEncoderReranker:
    """Cross-encoder neural reranker powered by Sentence-Transformers."""

    def __init__(self, model_name: str) -> None:
        self._model_name = model_name
        self._model: object | None = None

    def _load(self) -> object:
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self._model_name)
        return self._model

    def rerank(self, query: str, candidates: list[RetrievedCandidate], *, top_k: int = 8) -> list[RetrievedCandidate]:
        if not candidates:
            return []
        model = self._load()
        pairs = [(query, c.content) for c in candidates]
        scores = model.predict(pairs)  # type: ignore[attr-defined]
        for cand, score in zip(candidates, scores, strict=True):
            cand.rerank_score = float(score)
        return sorted(candidates, key=lambda c: c.rerank_score or 0.0, reverse=True)[:top_k]


class LexicalReranker:
    """Fast deterministic token-overlap + bigram + RRF reranker for CPU/test mode."""

    def rerank(self, query: str, candidates: list[RetrievedCandidate], *, top_k: int = 8) -> list[RetrievedCandidate]:
        if not candidates:
            return []
        q_tokens = _WORD_RE.findall(query.lower())
        q_set = set(q_tokens)
        q_bigrams = {f"{q_tokens[i]}_{q_tokens[i + 1]}" for i in range(len(q_tokens) - 1)}

        for cand in candidates:
            c_tokens = _WORD_RE.findall(cand.content.lower())
            c_set = set(c_tokens)
            c_bigrams = {f"{c_tokens[i]}_{c_tokens[i + 1]}" for i in range(len(c_tokens) - 1)}
            overlap = len(q_set & c_set) / max(len(q_set), 1)
            bigram_overlap = len(q_bigrams & c_bigrams) / max(len(q_bigrams), 1) if q_bigrams else 0.0
            base = cand.rrf_score * 10.0 + (cand.vector_score or 0.0) * 0.3
            cand.rerank_score = round(0.55 * overlap + 0.25 * bigram_overlap + 0.20 * min(base, 1.0), 6)

        return sorted(candidates, key=lambda c: c.rerank_score or 0.0, reverse=True)[:top_k]


_reranker_instance: Reranker | None = None


def get_reranker() -> Reranker:
    global _reranker_instance
    if _reranker_instance is not None:
        return _reranker_instance

    settings = get_settings()
    if settings.reranker_provider == "local":
        try:
            import sentence_transformers  # noqa: F401

            _reranker_instance = CrossEncoderReranker(settings.reranker_model)
            return _reranker_instance
        except ImportError:
            logger.warning("cross_encoder_unavailable_using_lexical_reranker")

    _reranker_instance = LexicalReranker()
    return _reranker_instance


def reset_reranker() -> None:
    global _reranker_instance
    _reranker_instance = None

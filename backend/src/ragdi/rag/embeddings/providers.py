"""Provider-independent embedding engine with batching, L2 normalization, caching, and dimension validation."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

from ragdi.core.config import get_settings
from ragdi.core.exceptions import ProviderError, ValidationError
from ragdi.observability.logging import get_logger

logger = get_logger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


class DeterministicHashEmbeddingProvider:
    """Fast, deterministic L2-normalized feature-hashing embedder for offline tests & CPU fallback."""

    def __init__(self, model_name: str = "deterministic-hash-v1", dimensions: int = 384) -> None:
        self._model_name = model_name
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _encode_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec
        # Unigrams + bigrams into signed feature buckets for stable lexical/semantic similarity
        features = list(tokens) + [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, "little")
            idx = val % self._dimensions
            sign = 1.0 if ((val >> 63) & 1) == 0 else -1.0
            vec[idx] += sign
        return l2_normalize(vec)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode_one(query)


class LocalSentenceTransformerProvider:
    """Local BGE / Sentence-Transformer embedding provider with BGE query instruction support."""

    def __init__(self, model_name: str, dimensions: int) -> None:
        self._model_name = model_name
        self._dimensions = dimensions
        self._model: object | None = None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _load(self) -> object:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self._model_name)
            except Exception as exc:
                raise ProviderError(f"Failed to load local embedding model '{self._model_name}': {exc}") from exc
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        encoded = model.encode(  # type: ignore[attr-defined]
            texts,
            batch_size=32,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        vectors: list[list[float]] = [list(map(float, row)) for row in encoded]
        for vec in vectors:
            if len(vec) != self._dimensions:
                raise ValidationError(f"Embedding dimension mismatch: expected {self._dimensions}, got {len(vec)}")
        return vectors

    def embed_query(self, query: str) -> list[float]:
        prefixed = (
            f"Represent this sentence for searching relevant passages: {query}"
            if "bge-" in self._model_name.lower()
            else query
        )
        return self.embed_texts([prefixed])[0]


class OllamaEmbeddingProvider:
    """Local Ollama /api/embed embedding provider (e.g. nomic-embed-text, bge-m3)."""

    def __init__(self, base_url: str, model_name: str, dimensions: int) -> None:
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        import httpx

        try:
            with httpx.Client(timeout=60) as client:
                resp = client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": self._model_name, "input": texts},
                )
                if resp.status_code >= 400:
                    raise ProviderError(
                        f"Ollama embeddings HTTP {resp.status_code}: {resp.text}"
                    )
                data = resp.json()
                embeddings = data.get("embeddings") or []
                return [l2_normalize(list(map(float, vec))) for vec in embeddings]
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(f"Ollama embedding request failed: {exc}") from exc

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class OpenAIEmbeddingProvider:
    """OpenAI embedding provider adapter."""

    def __init__(self, model_name: str, api_key: str, dimensions: int = 1536) -> None:
        self._model_name = model_name
        self._api_key = api_key
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        from openai import OpenAI

        client = OpenAI(api_key=self._api_key)
        resp = client.embeddings.create(model=self._model_name, input=texts)
        return [l2_normalize(list(item.embedding)) for item in resp.data]

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class CachedEmbeddingService:
    """Wraps an EmbeddingProvider with content-hash caching and batching."""

    def __init__(self, provider: EmbeddingProvider) -> None:
        self.provider = provider
        self._cache: dict[tuple[str, str], list[float]] = {}

    @property
    def model_name(self) -> str:
        return self.provider.model_name

    @property
    def dimensions(self) -> int:
        return self.provider.dimensions

    def embed_texts(self, texts: list[str], *, batch_size: int = 32) -> list[list[float]]:
        results: list[list[float] | None] = [None] * len(texts)
        missing_indices: list[int] = []
        missing_texts: list[str] = []
        missing_keys: list[tuple[str, str]] = []

        for idx, text in enumerate(texts):
            c_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            key = (self.provider.model_name, c_hash)
            cached = self._cache.get(key)
            if cached is not None:
                results[idx] = cached
            else:
                missing_indices.append(idx)
                missing_texts.append(text)
                missing_keys.append(key)

        for start in range(0, len(missing_texts), batch_size):
            batch = missing_texts[start : start + batch_size]
            batch_vecs = self.provider.embed_texts(batch)
            for offset, vec in enumerate(batch_vecs):
                if len(vec) != self.provider.dimensions:
                    raise ValidationError(
                        f"Dimension mismatch for {self.provider.model_name}: {len(vec)} != {self.provider.dimensions}"
                    )
                real_idx = missing_indices[start + offset]
                key = missing_keys[start + offset]
                self._cache[key] = vec
                results[real_idx] = vec

        return [r for r in results if r is not None]

    def embed_query(self, query: str) -> list[float]:
        vec = self.provider.embed_query(query)
        if len(vec) != self.provider.dimensions:
            raise ValidationError(f"Query embedding dimension mismatch: {len(vec)} != {self.provider.dimensions}")
        return vec


_cached_embedding_service: CachedEmbeddingService | None = None


def get_embedding_service() -> CachedEmbeddingService:
    global _cached_embedding_service
    if _cached_embedding_service is not None:
        return _cached_embedding_service

    settings = get_settings()
    if settings.embedding_provider == "deterministic":
        provider: EmbeddingProvider = DeterministicHashEmbeddingProvider(
            model_name="deterministic-hash-v1", dimensions=settings.embedding_dimensions
        )
    elif settings.embedding_provider == "ollama":
        provider = OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_embedding_model,
            dimensions=settings.embedding_dimensions,
        )
    elif settings.embedding_provider == "openai":
        api_key = settings.openai_api_key.get_secret_value()
        if not api_key:
            raise ProviderError("OPENAI_API_KEY is required for OpenAI embeddings")
        provider = OpenAIEmbeddingProvider(
            model_name=settings.embedding_model,
            api_key=api_key,
            dimensions=settings.embedding_dimensions,
        )
    else:
        try:
            import sentence_transformers  # noqa: F401

            provider = LocalSentenceTransformerProvider(
                model_name=settings.embedding_model,
                dimensions=settings.embedding_dimensions,
            )
        except ImportError:
            logger.warning(
                "sentence_transformers_missing_using_deterministic_fallback",
                model=settings.embedding_model,
            )
            provider = DeterministicHashEmbeddingProvider(
                model_name=f"fallback-{settings.embedding_model}",
                dimensions=settings.embedding_dimensions,
            )

    _cached_embedding_service = CachedEmbeddingService(provider)
    return _cached_embedding_service


def reset_embedding_service() -> None:
    global _cached_embedding_service
    _cached_embedding_service = None

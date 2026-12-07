"""Unified streaming LLM provider abstraction for Ollama, OpenAI, Google Gemini, and deterministic test mode."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from ragdi.core.config import get_settings
from ragdi.core.exceptions import AuthorizationError, ProviderError

ABSTENTION_TEXT = "The available documents do not contain sufficient information to answer this question."


@dataclass
class LLMGenerationStats:
    provider_name: str
    model_name: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMProvider(Protocol):
    @property
    def provider_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    def stream_chat(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        stats_out: LLMGenerationStats | None = None,
    ) -> AsyncIterator[str]: ...

    async def health_check(self) -> bool: ...


class OllamaLLMProvider:
    """Local/host Ollama streaming chat provider."""

    def __init__(self, base_url: str, model: str, timeout_seconds: int = 90) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._timeout = timeout_seconds

    @property
    def provider_name(self) -> str:
        return "ollama"

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_chat(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        stats_out: LLMGenerationStats | None = None,
    ) -> AsyncIterator[str]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if self._model.lower().startswith("qwen3"):
            payload["think"] = False
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream("POST", f"{self._base_url}/api/chat", json=payload) as resp:
                    if resp.status_code >= 400:
                        body = await resp.aread()
                        raise ProviderError(
                            f"Ollama returned HTTP {resp.status_code}: {body.decode('utf-8', 'replace')}"
                        )
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        chunk = json.loads(line)
                        msg = chunk.get("message") or {}
                        delta = msg.get("content", "")
                        if delta:
                            yield str(delta)
                        if chunk.get("done") and stats_out is not None:
                            stats_out.prompt_tokens = int(chunk.get("prompt_eval_count") or 0)
                            stats_out.completion_tokens = int(chunk.get("eval_count") or 0)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(f"Ollama request failed: {exc}") from exc

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> list[dict[str, object]]:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                if resp.status_code != 200:
                    return []
                models = resp.json().get("models") or []
                return [
                    {
                        "name": str(m.get("name", "")),
                        "size_bytes": int(m.get("size") or 0),
                        "parameter_size": str((m.get("details") or {}).get("parameter_size", "")),
                        "quantization": str((m.get("details") or {}).get("quantization_level", "")),
                    }
                    for m in models
                    if m.get("name")
                ]
        except Exception:
            return []


class OpenAILLMProvider:
    """OpenAI chat completion provider (explicit admin opt-in required)."""

    def __init__(self, api_key: str, model: str, timeout_seconds: int = 90) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    @property
    def provider_name(self) -> str:
        return "openai"

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_chat(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        stats_out: LLMGenerationStats | None = None,
    ) -> AsyncIterator[str]:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=self._api_key, timeout=self._timeout)
        try:
            completions_api: Any = client.chat.completions
            stream: Any = await completions_api.create(
                model=self._model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
                stream_options={"include_usage": True},
            )
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield str(chunk.choices[0].delta.content)
                if getattr(chunk, "usage", None) is not None and stats_out is not None:
                    stats_out.prompt_tokens = int(chunk.usage.prompt_tokens or 0)
                    stats_out.completion_tokens = int(chunk.usage.completion_tokens or 0)
        except Exception as exc:
            raise ProviderError(f"OpenAI request failed: {exc}") from exc

    async def health_check(self) -> bool:
        return bool(self._api_key)


class GeminiLLMProvider:
    """Google Gemini provider using google-genai SDK."""

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_chat(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float = 0.1,
        max_tokens: int = 1024,
        stats_out: LLMGenerationStats | None = None,
    ) -> AsyncIterator[str]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self._api_key)
        system_parts = [m["content"] for m in messages if m["role"] == "system"]
        user_turns = [m["content"] for m in messages if m["role"] != "system"]
        prompt = "\n\n".join(user_turns)
        try:
            resp = await client.aio.models.generate_content(
                model=self._model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction="\n".join(system_parts) if system_parts else None,
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                ),
            )
            text = resp.text or ""
            for token in re.findall(r"\S+\s*", text):
                yield token
            if stats_out is not None and resp.usage_metadata is not None:
                stats_out.prompt_tokens = int(resp.usage_metadata.prompt_token_count or 0)
                stats_out.completion_tokens = int(resp.usage_metadata.candidates_token_count or 0)
        except Exception as exc:
            raise ProviderError(f"Gemini request failed: {exc}") from exc

    async def health_check(self) -> bool:
        return bool(self._api_key)


class DeterministicTestLLMProvider:
    """Grounded extractive synthesizer for deterministic CI and offline evaluations."""

    def __init__(self, model_name: str = "deterministic-rag-v1") -> None:
        self._model = model_name

    @property
    def provider_name(self) -> str:
        return "deterministic"

    @property
    def model_name(self) -> str:
        return self._model

    async def stream_chat(
        self,
        *,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int = 1024,
        stats_out: LLMGenerationStats | None = None,
    ) -> AsyncIterator[str]:
        _ = temperature, max_tokens
        user_msg = messages[-1]["content"]
        q_match = re.search(r"<user_question>\s*(.*?)\s*</user_question>", user_msg, re.DOTALL)
        question = q_match.group(1).strip() if q_match else user_msg.strip()
        stop_words = {
            "what",
            "which",
            "when",
            "where",
            "does",
            "have",
            "this",
            "that",
            "from",
            "with",
            "between",
            "about",
            "according",
            "many",
            "much",
            "were",
            "company",
            "acme",
            "corporation",
            "please",
            "verify",
            "documents",
            "records",
            "audit",
            "compliance",
        }
        q_words = {w for w in re.findall(r"[a-z0-9]{3,}", question.lower()) if w not in stop_words}

        source_blocks = re.findall(r"<source index=\"(\d+)\"[^>]*>\s*(.*?)\s*</source>", user_msg, re.DOTALL)
        scored: list[tuple[float, int, str, str]] = []
        for idx_str, body in source_blocks:
            clean_body = re.sub(r"\s+", " ", body).strip()
            words = set(re.findall(r"[a-z0-9]{3,}", clean_body.lower()))
            overlap = len(q_words & words)
            ratio = overlap / max(len(q_words), 1)
            if overlap >= min(2, len(q_words)) and ratio >= 0.45:
                scored.append((ratio, overlap, idx_str, clean_body))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        if not scored:
            answer = ABSTENTION_TEXT
        else:
            lines: list[str] = []
            for _ratio, _ov, idx_str, body in scored[:3]:
                sentences = re.split(r"(?<=[.!?])\s+", body)
                best_sent = max(
                    sentences,
                    key=lambda s: len(q_words & set(re.findall(r"[a-z0-9]{3,}", s.lower()))),
                )
                lines.append(f"{best_sent.strip()} [{idx_str}]")
            answer = " ".join(lines)

        for chunk in re.findall(r"\S+\s*", answer):
            yield chunk
        if stats_out is not None:
            stats_out.prompt_tokens = len(user_msg.split())
            stats_out.completion_tokens = len(answer.split())

    async def health_check(self) -> bool:
        return True


def resolve_llm_provider(
    *,
    provider_name: str | None = None,
    model_name: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    org_external_approved: bool = False,
) -> LLMProvider:
    """Resolve an authorized LLM provider, blocking silent external data transmission."""
    settings = get_settings()
    chosen = (provider_name or settings.llm_provider).lower()

    if chosen == "deterministic":
        return DeterministicTestLLMProvider(model_name or "deterministic-rag-v1")

    if chosen == "ollama":
        return OllamaLLMProvider(
            base_url=base_url or settings.ollama_base_url,
            model=model_name or settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )

    if chosen in {"openai", "gemini"}:
        if not settings.allow_external_llm_providers and not org_external_approved:
            raise AuthorizationError(
                f"External provider '{chosen}' is disabled. "
                "An organization administrator must explicitly approve external processing."
            )
        if chosen == "openai":
            key = api_key or settings.openai_api_key.get_secret_value()
            if not key:
                raise ProviderError("OpenAI API key is not configured")
            return OpenAILLMProvider(
                api_key=key,
                model=model_name or settings.openai_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        key = api_key or settings.gemini_api_key.get_secret_value()
        if not key:
            raise ProviderError("Google Gemini API key is not configured")
        return GeminiLLMProvider(api_key=key, model=model_name or settings.gemini_model)

    raise ProviderError(f"Unsupported LLM provider '{chosen}'")

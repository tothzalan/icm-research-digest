"""Thin DeepSeek client via the OpenAI-compatible Chat Completions API."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError

from icm_app.config import Settings

FENCE_PATTERN = re.compile(r"^```(?:json|markdown|md)?\s*\n(.*?)\n```\s*$", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    reasoning_tokens: int = 0
    latency_ms: float = 0.0
    attempts: int = 1
    finish_reason: str | None = None

    def usage_dict(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cache_hit_tokens": self.cache_hit_tokens,
            "cache_miss_tokens": self.cache_miss_tokens,
            "reasoning_tokens": self.reasoning_tokens,
        }


def _extract_usage_metrics(usage: Any) -> dict[str, int]:
    """Extract standard, cache-hit/miss, and reasoning token counts from DeepSeek usage."""
    prompt_tokens = getattr(usage, "prompt_tokens", 0) or 0
    completion_tokens = getattr(usage, "completion_tokens", 0) or 0
    total_tokens = getattr(usage, "total_tokens", 0) or 0

    raw_hit = getattr(usage, "prompt_cache_hit_tokens", None)
    if raw_hit is None:
        prompt_details = getattr(usage, "prompt_tokens_details", None)
        raw_hit = getattr(prompt_details, "cached_tokens", 0)
    cache_hit_tokens = int(raw_hit or 0)

    raw_miss = getattr(usage, "prompt_cache_miss_tokens", None)
    if raw_miss is None:
        cache_miss_tokens = max(0, int(prompt_tokens) - cache_hit_tokens)
    else:
        cache_miss_tokens = int(raw_miss or 0)

    completion_details = getattr(usage, "completion_tokens_details", None)
    reasoning_tokens = int(getattr(completion_details, "reasoning_tokens", 0) or 0)

    return {
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "total_tokens": int(total_tokens),
        "cache_hit_tokens": cache_hit_tokens,
        "cache_miss_tokens": cache_miss_tokens,
        "reasoning_tokens": reasoning_tokens,
    }


def strip_code_fence(text: str) -> str:
    """Remove an accidental outer markdown code fence from LLM output."""
    cleaned = text.strip()
    match = FENCE_PATTERN.match(cleaned)
    if match:
        return match.group(1).strip()
    return cleaned


class DeepSeekClient:
    """OpenAI-compatible client configured for DeepSeek."""

    def __init__(self, settings: Settings, max_retries: int = 3) -> None:
        api_key = settings.require_api_key()
        self.model = settings.deepseek_model
        self.max_retries = max(1, max_retries)
        self._client = OpenAI(
            api_key=api_key,
            base_url=settings.deepseek_base_url,
            timeout=90.0,
        )

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        expect_json: bool = False,
        temperature: float = 0.2,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
        }
        if expect_json:
            kwargs["response_format"] = {"type": "json_object"}

        last_exc: Exception | None = None
        t0 = time.perf_counter()
        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._client.chat.completions.create(**kwargs)
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                choice = response.choices[0]
                raw_content = choice.message.content or ""
                cleaned = strip_code_fence(raw_content)

                if expect_json:
                    # Validate JSON immediately so callers receive valid JSON text
                    json.loads(cleaned)

                metrics = _extract_usage_metrics(response.usage)
                return LLMResponse(
                    content=cleaned,
                    model=response.model or self.model,
                    latency_ms=latency_ms,
                    attempts=attempt,
                    finish_reason=getattr(choice, "finish_reason", None),
                    **metrics,
                )
            except (RateLimitError, APITimeoutError, APIConnectionError) as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(min(2**attempt, 8))
                    continue
                raise
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"DeepSeek returned invalid JSON for a JSON-contract stage: {exc}"
                ) from exc

        raise RuntimeError(f"DeepSeek request failed after {self.max_retries} attempts: {last_exc}")

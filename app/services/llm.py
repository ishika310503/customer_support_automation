"""Thin wrapper around the Claude Messages API returning schema-validated JSON."""

import json
import logging
from typing import Any, Protocol

import anthropic

from app.config import get_settings

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(Exception):
    """The model call failed or returned unusable output."""


class LLMRefusal(LLMError):
    """The model declined the request (stop_reason == "refusal")."""


class LLM(Protocol):
    async def json_completion(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        effort: str = "medium",
        max_tokens: int = 16000,
    ) -> dict[str, Any]: ...


def build_llm() -> "LLM":
    """Pick the LLM provider from LLM_PROVIDER ("claude" or "gemini")."""
    if get_settings().llm_provider == "gemini":
        from app.services.llm_gemini import GeminiLLMClient

        return GeminiLLMClient()
    return LLMClient()


class LLMClient:
    """Claude (Anthropic) implementation."""

    def __init__(
        self,
        client: anthropic.AsyncAnthropic | None = None,
        model: str | None = None,
        enable_fallback: bool | None = None,
    ) -> None:
        settings = get_settings()
        # Zero-arg client resolves ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = client or anthropic.AsyncAnthropic()
        self.model = model or settings.anthropic_model
        self.enable_fallback = (
            settings.enable_refusal_fallback if enable_fallback is None else enable_fallback
        )

    async def json_completion(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        effort: str = "medium",
        max_tokens: int = 16000,
    ) -> dict[str, Any]:
        """Call Claude with structured outputs; returns the parsed JSON object."""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": messages,
            "output_config": {
                "effort": effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        }
        try:
            if self.enable_fallback:
                # Server-side fallback: a refused request is re-run on a fallback model in the same call.
                response = await self.client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **kwargs
                )
            else:
                response = await self.client.messages.create(**kwargs)
        except anthropic.RateLimitError as exc:
            raise LLMError("Rate limited by Claude API after retries") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Could not reach Claude API") from exc

        if response.stop_reason == "refusal":
            category = getattr(response.stop_details, "category", None) if response.stop_details else None
            raise LLMRefusal(f"Model declined the request (category={category})")
        if response.stop_reason == "max_tokens":
            raise LLMError("Model output truncated at max_tokens")

        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise LLMError("Model returned no text block")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError("Model returned invalid JSON") from exc

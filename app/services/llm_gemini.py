"""Google Gemini implementation of the LLM interface (free tier friendly)."""

import asyncio
import copy
import json
import logging
from typing import Any

from app.config import get_settings
from app.services.llm import LLMError, LLMRefusal

logger = logging.getLogger(__name__)

RETRYABLE = {429, 500, 503}
BLOCKED_REASONS = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"}


def _strip_additional_properties(schema: Any) -> Any:
    """Gemini's schema support is a subset of JSON Schema; output is validated after parsing anyway."""
    if isinstance(schema, dict):
        return {k: _strip_additional_properties(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_strip_additional_properties(v) for v in schema]
    return schema


def to_gemini_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map Claude-style user/assistant turns to Gemini user/model contents."""
    return [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages
    ]


class GeminiLLMClient:
    def __init__(self, client: Any | None = None, model: str | None = None, max_attempts: int = 4) -> None:
        if client is None:
            from google import genai  # optional dependency: pip install .[gemini]

            client = genai.Client()  # reads GEMINI_API_KEY
        self.client = client
        self.model = model or get_settings().gemini_model
        self.max_attempts = max_attempts

    async def json_completion(
        self,
        *,
        system: str,
        messages: list[dict[str, Any]],
        schema: dict[str, Any],
        effort: str = "medium",  # accepted for interface parity; not used by Gemini
        max_tokens: int = 16000,
    ) -> dict[str, Any]:
        from google.genai import errors

        config = {
            "system_instruction": system,
            "response_mime_type": "application/json",
            "response_json_schema": _strip_additional_properties(copy.deepcopy(schema)),
            "max_output_tokens": max_tokens,
        }
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = await self.client.aio.models.generate_content(
                    model=self.model, contents=to_gemini_contents(messages), config=config
                )
                break
            except errors.APIError as exc:
                # Free tier: 429 = per-minute quota, 500/503 = temporary overload. Back off and retry.
                if exc.code in RETRYABLE and attempt < self.max_attempts:
                    delay = 2 ** attempt * 2
                    logger.info("Gemini returned %s, retrying in %ss", exc.code, delay)
                    await asyncio.sleep(delay)
                    continue
                raise LLMError(f"Gemini API error {exc.code}: {exc.message}") from exc

        feedback = getattr(response, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            raise LLMRefusal(f"Gemini blocked the prompt ({feedback.block_reason})")
        if not response.candidates:
            raise LLMError("Gemini returned no candidates")
        finish = getattr(response.candidates[0].finish_reason, "name", str(response.candidates[0].finish_reason))
        if finish in BLOCKED_REASONS:
            raise LLMRefusal(f"Gemini declined the request ({finish})")
        if finish == "MAX_TOKENS":
            raise LLMError("Gemini output truncated at max_output_tokens")

        text = response.text
        if not text:
            raise LLMError("Gemini returned no text")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError("Gemini returned invalid JSON") from exc

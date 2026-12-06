"""Gemini adapter (``google-genai`` SDK) using JSON-schema constrained output."""

import asyncio

from google import genai
from google.genai import errors, types

from app.core.config import Settings
from app.integrations.ai.base import LLMError, LLMRequest, LLMResult


class GeminiProvider:
    name = "gemini"

    def __init__(self, settings: Settings) -> None:
        assert settings.gemini_api_key is not None
        self._model = settings.ai_model
        self._timeout = settings.ai_timeout_seconds
        self._client = genai.Client(
            api_key=settings.gemini_api_key.get_secret_value(),
            http_options=types.HttpOptions(timeout=int(settings.ai_timeout_seconds * 1000)),
        )

    async def generate_structured(self, request: LLMRequest) -> LLMResult:
        config = types.GenerateContentConfig(
            system_instruction=request.system,
            response_mime_type="application/json",
            response_json_schema=request.json_schema,
            temperature=request.temperature,
        )
        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self._model, contents=request.prompt, config=config
                ),
                timeout=self._timeout + 5,
            )
        except TimeoutError as exc:
            raise LLMError("The AI service timed out", retryable=True) from exc
        except errors.ServerError as exc:
            raise LLMError(f"AI service error ({exc.code})", retryable=True) from exc
        except errors.ClientError as exc:
            # 429 is a rate limit (retryable); other 4xx are configuration or request errors.
            raise LLMError(f"AI request rejected ({exc.code})", retryable=exc.code == 429) from exc
        except errors.APIError as exc:
            raise LLMError(f"AI service error ({exc.code})", retryable=True) from exc
        text = response.text
        if not text:
            reason = None
            if response.candidates:
                reason = response.candidates[0].finish_reason
            raise LLMError(f"The AI service returned no content ({reason or 'empty'})")
        usage = response.usage_metadata
        return LLMResult(
            text=text,
            model=response.model_version or self._model,
            tokens_in=usage.prompt_token_count if usage else None,
            tokens_out=usage.candidates_token_count if usage else None,
        )

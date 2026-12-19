"""NVIDIA API Catalog / NIM adapter (OpenAI-compatible ``/chat/completions``).

Hosted models at https://build.nvidia.com use ``NVIDIA_BASE_URL`` (default
``https://integrate.api.nvidia.com/v1``); a self-hosted NIM container exposes the same API, so point
the base URL at it instead. The JSON schema goes in the system prompt and, where the model supports
it, as OpenAI-style ``response_format: json_schema`` (constrained decoding). Models that reject that
option are retried once with the prompt alone; the caller validates the result either way and asks
for a repair if needed.
"""

import json
import re

import httpx
import structlog

from app.core.config import Settings
from app.integrations.ai.base import LLMError, LLMRequest, LLMResult

# Some models wrap JSON in a Markdown fence or emit a <think> block first; keep only the JSON.
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)

logger = structlog.stdlib.get_logger(__name__)


def _clean(text: str) -> str:
    text = _THINK.sub("", text).strip()
    match = _FENCE.match(text)
    return match.group(1) if match else text


class NvidiaProvider:
    name = "nvidia"

    def __init__(self, settings: Settings) -> None:
        assert settings.nvidia_api_key is not None
        self._model = settings.ai_model
        self._base_url = settings.nvidia_base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {settings.nvidia_api_key.get_secret_value()}",
            "Accept": "application/json",
        }
        self._timeout = settings.ai_timeout_seconds

    async def _post(self, body: dict[str, object]) -> httpx.Response:
        # A client per call: Celery runs every task in a fresh event loop.
        async with httpx.AsyncClient(
            base_url=self._base_url, headers=self._headers, timeout=self._timeout
        ) as client:
            try:
                return await client.post("/chat/completions", json=body)
            except httpx.TimeoutException as exc:
                raise LLMError("The AI service timed out", retryable=True) from exc
            except httpx.HTTPError as exc:
                raise LLMError(
                    f"AI service unreachable ({type(exc).__name__})", retryable=True
                ) from exc

    async def generate_structured(self, request: LLMRequest) -> LLMResult:
        system = (
            f"{request.system}\n\nRespond with a single JSON object only (no prose, no Markdown) "
            f"that conforms to this JSON Schema:\n{json.dumps(request.json_schema)}"
        )
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": request.prompt},
            ],
            "temperature": request.temperature,
            "max_tokens": 8192,
            "stream": False,
        }
        constrained = {
            **body,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": request.task, "schema": request.json_schema},
            },
            # Reasoning models (Nemotron, ...) otherwise spend the token budget "thinking" and
            # return no answer; the plan is validated and reviewed anyway.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        response = await self._post(constrained)
        if response.status_code in (400, 422):
            # Model rejects the extra options; the prompt alone still asks for JSON.
            logger.warning(
                "nvidia_structured_output_unsupported",
                model=self._model,
                detail=response.text[:300],
            )
            response = await self._post(body)

        status = response.status_code
        if status >= 400:
            logger.warning(
                "nvidia_request_failed",
                model=self._model,
                status=status,
                detail=response.text[:500],
            )
            # 429 (rate limit) and 5xx are transient; other 4xx are config or request errors.
            raise LLMError(
                f"AI request rejected ({status})", retryable=status == 429 or status >= 500
            )
        try:
            data = response.json()
            choice = data["choices"][0]
            text = _clean(choice["message"].get("content") or "")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("The AI service returned an unexpected response") from exc
        if not text:
            raise LLMError(
                f"The AI service returned no content ({choice.get('finish_reason') or 'empty'})"
            )
        usage = data.get("usage") or {}
        return LLMResult(
            text=text,
            model=data.get("model") or self._model,
            tokens_in=usage.get("prompt_tokens"),
            tokens_out=usage.get("completion_tokens"),
        )

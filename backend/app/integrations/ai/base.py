"""LLM access behind an interface (ARCHITECTURE §9, §11).

Providers only turn a rendered prompt into JSON matching a schema. Everything that makes the
output safe to use (grounding, domain rules, trainer approval) lives in ``app.modules.ai_plans``.
The fake provider is refused in production by Settings validation.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class LLMRequest:
    task: str  # "workout" | "nutrition" | "alternatives"
    system: str
    prompt: str
    json_schema: dict[str, Any]
    # Structured inputs the prompt was rendered from (the fake provider builds its answer from
    # these; real providers ignore them).
    variables: dict[str, Any] = field(default_factory=dict)
    temperature: float = 0.4


@dataclass(frozen=True, slots=True)
class LLMResult:
    text: str
    model: str
    tokens_in: int | None
    tokens_out: int | None


class LLMError(Exception):
    """Provider failure. ``retryable`` marks transient errors (timeouts, 5xx, rate limits)."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class LLMProvider(Protocol):
    name: str

    async def generate_structured(self, request: LLMRequest) -> LLMResult: ...


class DisabledProvider:
    name = "disabled"

    async def generate_structured(self, request: LLMRequest) -> LLMResult:
        raise LLMError("AI drafts are not configured on this server")


def build_llm_provider(settings: Settings) -> LLMProvider:
    if settings.ai_provider == "gemini":
        from app.integrations.ai.gemini import GeminiProvider

        return GeminiProvider(settings)
    if settings.ai_provider == "nvidia":
        from app.integrations.ai.nvidia import NvidiaProvider

        return NvidiaProvider(settings)
    if settings.ai_provider == "fake":
        from app.integrations.ai.fake import FakeProvider

        return FakeProvider()
    return DisabledProvider()

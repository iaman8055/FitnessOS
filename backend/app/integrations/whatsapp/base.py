"""WhatsApp Business messaging behind an interface (ARCHITECTURE §11).

Adapters only talk to the provider. Business rules (24 h service window, opt-in, opt-out,
which templates may be sent) live in ``app.modules.whatsapp``. The fake adapter is refused in
production by Settings validation.
"""

import re
from dataclasses import dataclass, field
from typing import Protocol

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class WhatsAppCreds:
    waba_id: str
    phone_number_id: str
    access_token: str


@dataclass(frozen=True, slots=True)
class PhoneInfo:
    display_phone: str
    verified_name: str | None


@dataclass(frozen=True, slots=True)
class TemplateInfo:
    name: str
    language: str
    category: str
    status: str
    body: str | None
    param_count: int
    components: list[dict[str, object]] = field(default_factory=list)


class WhatsAppError(Exception):
    """Provider failure. ``code`` is the provider's error code when there is one."""

    def __init__(self, message: str, *, code: int | None = None, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class WhatsAppClient(Protocol):
    name: str

    async def phone_info(self, creds: WhatsAppCreds) -> PhoneInfo: ...

    async def list_templates(self, creds: WhatsAppCreds) -> list[TemplateInfo]: ...

    async def send_text(self, creds: WhatsAppCreds, to: str, body: str) -> str:
        """Returns the provider message id (wamid)."""
        ...

    async def send_template(
        self, creds: WhatsAppCreds, to: str, name: str, language: str, params: list[str]
    ) -> str: ...


class DisabledClient:
    name = "disabled"

    async def phone_info(self, creds: WhatsAppCreds) -> PhoneInfo:
        raise WhatsAppError("WhatsApp is not configured on this server")

    async def list_templates(self, creds: WhatsAppCreds) -> list[TemplateInfo]:
        raise WhatsAppError("WhatsApp is not configured on this server")

    async def send_text(self, creds: WhatsAppCreds, to: str, body: str) -> str:
        raise WhatsAppError("WhatsApp is not configured on this server")

    async def send_template(
        self, creds: WhatsAppCreds, to: str, name: str, language: str, params: list[str]
    ) -> str:
        raise WhatsAppError("WhatsApp is not configured on this server")


_PARAM = re.compile(r"\{\{\s*(\w+)\s*\}\}")


def body_params(text: str | None) -> int:
    """Number of distinct ``{{n}}`` placeholders in a template body."""
    return len(set(_PARAM.findall(text or "")))


def render_template(body: str | None, params: list[str]) -> str:
    """Local preview of what the recipient sees (stored with the outbound message)."""
    if not body:
        return ""
    names = list(dict.fromkeys(_PARAM.findall(body)))
    values = dict(zip(names, params, strict=False))
    return _PARAM.sub(lambda m: values.get(m.group(1), m.group(0)), body)


def wa_recipient(phone_e164: str) -> str:
    """Our phones are E.164 with '+'; the Cloud API takes digits only."""
    return phone_e164.lstrip("+")


def build_whatsapp_client(settings: Settings) -> WhatsAppClient:
    if settings.whatsapp_provider == "meta":
        from app.integrations.whatsapp.meta_cloud import MetaCloudClient

        return MetaCloudClient(settings)
    if settings.whatsapp_provider == "fake":
        from app.integrations.whatsapp.fake import FakeWhatsAppClient

        return FakeWhatsAppClient()
    return DisabledClient()

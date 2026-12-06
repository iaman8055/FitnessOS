"""Development/test WhatsApp adapter: no network. Sends succeed with a fake wamid (except to
numbers ending in 0000, which fail like an undeliverable number) and two sample templates are
"approved". Refused in production by Settings validation."""

import uuid

from app.integrations.whatsapp.base import (
    PhoneInfo,
    TemplateInfo,
    WhatsAppCreds,
    WhatsAppError,
    body_params,
)

_TEMPLATES = (
    (
        "enquiry_follow_up",
        "en",
        "marketing",
        "Hi {{1}}, thanks for asking about {{2}}. "
        "Would you like to book a free trial session this week?",
    ),
    (
        "visit_reminder",
        "en",
        "utility",
        "Hi {{1}}, a reminder of your gym visit on {{2}}. "
        "Reply here if you need to change the time.",
    ),
)


class FakeWhatsAppClient:
    name = "fake"

    def __init__(self) -> None:
        self.sent: list[dict[str, object]] = []

    async def phone_info(self, creds: WhatsAppCreds) -> PhoneInfo:
        if creds.access_token.startswith("invalid"):
            raise WhatsAppError("WhatsApp rejected the request: invalid token", code=190)
        return PhoneInfo(
            display_phone=f"+1 555 {creds.phone_number_id[-7:]}", verified_name="Test Gym"
        )

    async def list_templates(self, creds: WhatsAppCreds) -> list[TemplateInfo]:
        return [
            TemplateInfo(name, lang, cat, "approved", body, body_params(body))
            for name, lang, cat, body in _TEMPLATES
        ]

    def _wamid(self, to: str) -> str:
        if to.endswith("0000"):
            raise WhatsAppError("This number can't receive WhatsApp messages.", code=131026)
        return f"wamid.FAKE{uuid.uuid4().hex}"

    async def send_text(self, creds: WhatsAppCreds, to: str, body: str) -> str:
        wamid = self._wamid(to)
        self.sent.append({"to": to, "type": "text", "body": body, "wamid": wamid})
        return wamid

    async def send_template(
        self, creds: WhatsAppCreds, to: str, name: str, language: str, params: list[str]
    ) -> str:
        wamid = self._wamid(to)
        self.sent.append(
            {"to": to, "type": "template", "name": name, "params": params, "wamid": wamid}
        )
        return wamid

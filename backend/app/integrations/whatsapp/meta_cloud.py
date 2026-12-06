"""Meta WhatsApp Cloud API adapter (Graph API over httpx). Official API only."""

from typing import Any

import httpx

from app.core.config import Settings
from app.integrations.whatsapp.base import (
    PhoneInfo,
    TemplateInfo,
    WhatsAppCreds,
    WhatsAppError,
    body_params,
    wa_recipient,
)

# Graph error codes worth translating (others are reported verbatim).
_RATE_LIMITED = {4, 80007, 130429, 131048, 131056}
_MESSAGES = {
    190: "The WhatsApp access token expired or was revoked. Reconnect the account.",
    131047: "More than 24 hours since the customer's last message. Send an approved template.",
    131026: "This number can't receive WhatsApp messages.",
    131051: "This message type isn't supported.",
    132000: "The template's parameter count doesn't match.",
    132001: "That template doesn't exist in this language or isn't approved.",
    470: "More than 24 hours since the customer's last message. Send an approved template.",
}
_MAX_TEMPLATE_PAGES = 20


class MetaCloudClient:
    name = "meta"

    def __init__(self, settings: Settings) -> None:
        self._base = f"{settings.whatsapp_graph_url.rstrip('/')}/{settings.whatsapp_graph_version}"
        self._timeout = settings.whatsapp_timeout_seconds

    async def _request(
        self,
        method: str,
        url: str,
        creds: WhatsAppCreds,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {creds.access_token}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.request(method, url, headers=headers, params=params, json=json)
        except httpx.TimeoutException as exc:
            raise WhatsAppError("WhatsApp timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise WhatsAppError("Couldn't reach WhatsApp", retryable=True) from exc
        try:
            data: dict[str, Any] = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400 or "error" in data:
            err = data.get("error") or {}
            raw_code = err.get("code")
            code = raw_code if isinstance(raw_code, int) else None
            detail = err.get("error_data", {}).get("details") or err.get("message")
            message = (
                _MESSAGES.get(code) if code is not None else None
            ) or f"WhatsApp rejected the request: {detail or resp.status_code}"
            raise WhatsAppError(
                message,
                code=code,
                retryable=resp.status_code >= 500 or code in _RATE_LIMITED,
            )
        return data

    async def phone_info(self, creds: WhatsAppCreds) -> PhoneInfo:
        data = await self._request(
            "GET",
            f"{self._base}/{creds.phone_number_id}",
            creds,
            params={"fields": "display_phone_number,verified_name"},
        )
        return PhoneInfo(
            display_phone=str(data.get("display_phone_number") or creds.phone_number_id),
            verified_name=data.get("verified_name"),
        )

    async def list_templates(self, creds: WhatsAppCreds) -> list[TemplateInfo]:
        url: str | None = f"{self._base}/{creds.waba_id}/message_templates"
        params: dict[str, Any] | None = {
            "fields": "name,language,category,status,components",
            "limit": 100,
        }
        out: list[TemplateInfo] = []
        for _ in range(_MAX_TEMPLATE_PAGES):
            if url is None:
                break
            data = await self._request("GET", url, creds, params=params)
            for t in data.get("data", []):
                components = t.get("components") or []
                body = next((c.get("text") for c in components if c.get("type") == "BODY"), None)
                out.append(
                    TemplateInfo(
                        name=t["name"],
                        language=t["language"],
                        category=str(t.get("category", "")).lower(),
                        status=str(t.get("status", "")).lower(),
                        body=body,
                        param_count=body_params(body),
                        components=components,
                    )
                )
            url = (data.get("paging") or {}).get("next")
            params = None  # the "next" URL already carries the query
        return out

    async def _send(self, creds: WhatsAppCreds, payload: dict[str, Any]) -> str:
        data = await self._request(
            "POST",
            f"{self._base}/{creds.phone_number_id}/messages",
            creds,
            json={"messaging_product": "whatsapp", "recipient_type": "individual", **payload},
        )
        try:
            return str(data["messages"][0]["id"])
        except (KeyError, IndexError, TypeError) as exc:
            raise WhatsAppError("WhatsApp returned no message id", retryable=True) from exc

    async def send_text(self, creds: WhatsAppCreds, to: str, body: str) -> str:
        return await self._send(
            creds,
            {
                "to": wa_recipient(to),
                "type": "text",
                "text": {"preview_url": False, "body": body},
            },
        )

    async def send_template(
        self, creds: WhatsAppCreds, to: str, name: str, language: str, params: list[str]
    ) -> str:
        template: dict[str, Any] = {"name": name, "language": {"code": language}}
        if params:
            template["components"] = [
                {"type": "body", "parameters": [{"type": "text", "text": p} for p in params]}
            ]
        return await self._send(
            creds, {"to": wa_recipient(to), "type": "template", "template": template}
        )

"""Cloud API webhook: signature check and payload parsing (no business logic, no I/O).

Meta signs the raw body with the app secret: ``X-Hub-Signature-256: sha256=<hex hmac>``. The
gym is resolved later from ``metadata.phone_number_id`` via a server-side lookup, never from
anything else in the payload (ARCHITECTURE §6).
"""

import hashlib
import hmac
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.core.identifiers import normalize_phone

MAX_TEXT = 4096


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256=").strip().lower())


def sign(app_secret: str, body: bytes) -> str:
    """Header value Meta would send (used by the dev simulator and tests)."""
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


@dataclass(frozen=True, slots=True)
class InboundMessage:
    wamid: str
    phone: str  # E.164 with '+'
    name: str | None
    type: str
    text: str
    at: datetime


@dataclass(frozen=True, slots=True)
class StatusUpdate:
    wamid: str
    status: str  # sent | delivered | read | failed
    at: datetime
    error: str | None


@dataclass(slots=True)
class PhoneBatch:
    phone_number_id: str
    messages: list[InboundMessage] = field(default_factory=list)
    statuses: list[StatusUpdate] = field(default_factory=list)


def _ts(value: Any) -> datetime:
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except (TypeError, ValueError, OverflowError):
        return datetime.now(tz=UTC)


def _text(m: dict[str, Any]) -> str:
    kind = m.get("type")
    if kind == "text":
        return str((m.get("text") or {}).get("body", ""))
    if kind == "button":
        return str((m.get("button") or {}).get("text", ""))
    if kind == "interactive":
        inter = m.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        return str(reply.get("title", ""))
    if kind in {"image", "video", "document"}:
        caption = (m.get(kind) or {}).get("caption")
        return f"[{kind}] {caption}" if caption else f"[{kind}]"
    if kind == "reaction":
        return f"[reaction] {(m.get('reaction') or {}).get('emoji', '')}".strip()
    return f"[{kind or 'unknown'}]"


def parse_webhook(payload: dict[str, Any]) -> list[PhoneBatch]:
    """Group a webhook delivery by business phone number. Unknown shapes are skipped."""
    batches: dict[str, PhoneBatch] = {}
    if payload.get("object") != "whatsapp_business_account":
        return []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            pnid = str((value.get("metadata") or {}).get("phone_number_id") or "")
            if not pnid:
                continue
            batch = batches.setdefault(pnid, PhoneBatch(pnid))
            names = {
                str(c.get("wa_id")): (c.get("profile") or {}).get("name")
                for c in value.get("contacts") or []
            }
            for m in value.get("messages") or []:
                wa_from, wamid = str(m.get("from") or ""), str(m.get("id") or "")
                phone = normalize_phone("+" + wa_from) if wa_from else None
                if not wamid or phone is None:
                    continue
                name = names.get(wa_from)
                batch.messages.append(
                    InboundMessage(
                        wamid=wamid[:128],
                        phone=phone,
                        name=str(name)[:120] if name else None,
                        type=str(m.get("type") or "unknown")[:16],
                        text=_text(m)[:MAX_TEXT],
                        at=_ts(m.get("timestamp")),
                    )
                )
            for st in value.get("statuses") or []:
                wamid, status = str(st.get("id") or ""), str(st.get("status") or "")
                if not wamid or status not in {"sent", "delivered", "read", "failed"}:
                    continue
                errors = st.get("errors") or []
                error = None
                if errors:
                    e = errors[0]
                    detail = (e.get("error_data") or {}).get("details") or e.get("title")
                    error = f"{e.get('code', '')} {detail or ''}".strip()[:300]
                batch.statuses.append(
                    StatusUpdate(wamid[:128], status, _ts(st.get("timestamp")), error)
                )
    return list(batches.values())

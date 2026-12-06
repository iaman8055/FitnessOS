"""Web Push (RFC 8030/8291/8292) behind an interface, via ``pywebpush`` (VAPID, aes128gcm).

The payload is encrypted for the browser; the push service only sees ciphertext. A 404/410
answer means the subscription is gone and must be deleted.
"""

import asyncio
import json
from dataclasses import dataclass
from typing import Any, Protocol

from pywebpush import WebPushException, webpush

from app.core.config import Settings


@dataclass(frozen=True, slots=True)
class PushTarget:
    endpoint: str
    p256dh: str
    auth: str


class PushError(Exception):
    def __init__(self, message: str, *, gone: bool = False, retryable: bool = False) -> None:
        super().__init__(message)
        self.gone = gone
        self.retryable = retryable


class PushSender(Protocol):
    public_key: str

    async def send(self, target: PushTarget, payload: dict[str, Any]) -> None: ...


class VapidPushSender:
    def __init__(self, settings: Settings) -> None:
        assert settings.webpush_vapid_public_key and settings.webpush_vapid_private_key
        self.public_key = settings.webpush_vapid_public_key
        self._private = settings.webpush_vapid_private_key.get_secret_value()
        self._subject = settings.webpush_subject

    def _send_sync(self, target: PushTarget, payload: dict[str, Any]) -> None:
        try:
            webpush(
                subscription_info={
                    "endpoint": target.endpoint,
                    "keys": {"p256dh": target.p256dh, "auth": target.auth},
                },
                data=json.dumps(payload),
                vapid_private_key=self._private,
                vapid_claims={"sub": self._subject},
                ttl=24 * 3600,
                timeout=10,
            )
        except WebPushException as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in (404, 410):
                raise PushError("Subscription expired", gone=True) from exc
            raise PushError(
                f"Push service rejected the message ({status or 'no response'})",
                retryable=status is None or status == 429 or status >= 500,
            ) from exc
        except OSError as exc:  # network errors from requests
            raise PushError("Couldn't reach the push service", retryable=True) from exc

    async def send(self, target: PushTarget, payload: dict[str, Any]) -> None:
        await asyncio.to_thread(self._send_sync, target, payload)


def build_push_sender(settings: Settings) -> PushSender | None:
    if settings.webpush_vapid_public_key and settings.webpush_vapid_private_key:
        return VapidPushSender(settings)
    return None

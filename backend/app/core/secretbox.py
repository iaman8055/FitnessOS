"""Encryption at rest for third-party credentials kept in the database (SECURITY.md T6).

``MultiFernet`` over ``INTEGRATION_ENCRYPTION_KEYS``: the first key encrypts, every key
decrypts, so keys rotate by prepending a new one and re-saving. Outside production a key is
derived from the JWT keyring when none is configured (dev data is still not plaintext; Settings
refuses to start production without real keys when WhatsApp is enabled).
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import Settings


class SecretBoxError(Exception):
    pass


class SecretBox:
    def __init__(self, settings: Settings) -> None:
        keys: list[bytes]
        if settings.integration_encryption_keys is not None:
            raw = settings.integration_encryption_keys.get_secret_value()
            keys = [k.strip().encode() for k in raw.split(",") if k.strip()]
        else:
            if settings.is_production:
                raise SecretBoxError("INTEGRATION_ENCRYPTION_KEYS is not configured")
            seed = next(iter(settings.signing_keys().values()))
            derived = hashlib.sha256(b"fitnessos-integration-dev|" + seed).digest()
            keys = [base64.urlsafe_b64encode(derived)]
        try:
            self._box = MultiFernet([Fernet(k) for k in keys])
        except ValueError as exc:
            raise SecretBoxError("INTEGRATION_ENCRYPTION_KEYS contains an invalid key") from exc

    def encrypt(self, plaintext: str) -> str:
        return self._box.encrypt(plaintext.encode()).decode()

    def decrypt(self, token: str) -> str:
        try:
            return self._box.decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise SecretBoxError("Stored credential can't be decrypted (key rotated?)") from exc


_boxes: dict[int, SecretBox] = {}


def secret_box(settings: Settings) -> SecretBox:
    """One box per Settings object (built lazily: a gym without WhatsApp never needs a key)."""
    box = _boxes.get(id(settings))
    if box is None:
        box = _boxes[id(settings)] = SecretBox(settings)
    return box

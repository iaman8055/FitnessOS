"""Password hashing (argon2id) and policy (SECURITY.md §2).

Policy: 10 to 128 characters, not a known-common password, not built from the user's own
identifiers, not a single repeated character. No composition rules (NIST SP 800-63B).
Hashing runs in a worker thread so the event loop isn't blocked (~50 ms per hash).
"""

import asyncio
import itertools
import re
from functools import lru_cache
from importlib.resources import files

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_LENGTH = 10
MAX_LENGTH = 128

# OWASP Password Storage Cheat Sheet argon2id baseline: m=19 MiB, t=2, p=1 (kept modest so a
# 2 vCPU VPS stays responsive). Changing parameters re-hashes existing users on next login.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

# Verified against when the account doesn't exist, so response time doesn't reveal it.
_DUMMY_HASH = _hasher.hash("fitnessos-timing-equaliser-not-a-real-password")


@lru_cache(maxsize=1)
def _common_passwords() -> frozenset[str]:
    text = files("app.security").joinpath("common_passwords.txt").read_text(encoding="utf-8")
    return frozenset(
        line.strip().lower() for line in text.splitlines() if line.strip() and line[0] != "#"
    )


class PasswordPolicyError(ValueError):
    pass


def check_policy(password: str, *, identifiers: tuple[str | None, ...] = ()) -> None:
    """Raise PasswordPolicyError with a user-facing message if the password is unacceptable."""
    if len(password) < MIN_LENGTH:
        raise PasswordPolicyError(f"Use at least {MIN_LENGTH} characters.")
    if len(password) > MAX_LENGTH:
        raise PasswordPolicyError(f"Use at most {MAX_LENGTH} characters.")
    lowered = password.lower()
    if len(set(lowered)) <= 2:
        raise PasswordPolicyError("This password is too easy to guess.")
    if lowered in _common_passwords() or _is_sequence(lowered):
        raise PasswordPolicyError("This password is too common. Choose something less predictable.")
    for ident in identifiers:
        if not ident:
            continue
        local = ident.lower().split("@")[0].lstrip("+")
        if len(local) >= 4 and local in lowered:
            raise PasswordPolicyError("Don't include your email, phone or name in your password.")


def _is_sequence(value: str) -> bool:
    """'1234567890', 'abcdefghij', '0987654321'… — monotone runs of digits or letters."""
    if not re.fullmatch(r"[0-9]+|[a-z]+", value):
        return False
    steps = {ord(b) - ord(a) for a, b in itertools.pairwise(value)}
    return steps in ({1}, {-1})


def hash_password_sync(password: str) -> str:
    return _hasher.hash(password)


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


def _verify(hashed: str | None, password: str) -> bool:
    try:
        return _hasher.verify(hashed or _DUMMY_HASH, password) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def verify_password(hashed: str | None, password: str) -> bool:
    """Constant-work verification. ``hashed=None`` (unknown user / no password) → always False."""
    return await asyncio.to_thread(_verify, hashed, password)


def needs_rehash(hashed: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed)
    except InvalidHashError:
        return True

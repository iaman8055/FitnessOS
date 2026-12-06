"""Access tokens (short-lived JWT) and opaque secrets (refresh, reset, invitation tokens).

JWT: HS256 with a ``kid`` keyring (ADR-018). Permissions are NOT embedded; they are resolved per
request so revocation is immediate. Opaque tokens are 256-bit random values stored only as
SHA-256 digests.
"""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.errors import UnauthenticatedError
from app.core.ids import new_id
from app.modules.auth.models import TokenScope

ALGORITHM = "HS256"
_LEEWAY_SECONDS = 10


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID
    scope: TokenScope
    gym_id: uuid.UUID | None
    gym_user_id: uuid.UUID | None
    expires_at: datetime
    jti: str
    support_session_id: uuid.UUID | None = None


class TokenExpiredError(UnauthenticatedError):
    code, title = "TOKEN_EXPIRED", "Access token expired"


def issue_access_token(
    settings: Settings,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    scope: TokenScope,
    gym_id: uuid.UUID | None = None,
    gym_user_id: uuid.UUID | None = None,
    support_session_id: uuid.UUID | None = None,
) -> tuple[str, datetime]:
    if not _shape_ok(scope, gym_id, gym_user_id, support_session_id):
        raise ValueError("tenant tokens need gym_id + (gym_user_id xor support session)")
    now = utcnow()
    expires_at = now + timedelta(seconds=settings.access_token_ttl_seconds)
    kid, key = next(iter(settings.signing_keys().items()))
    payload: dict[str, object] = {
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "sub": str(user_id),
        "sid": str(session_id),
        "scope": scope.value,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": str(new_id()),
    }
    if gym_id is not None:
        payload["gid"] = str(gym_id)
    if gym_user_id is not None:
        payload["gu"] = str(gym_user_id)
    if support_session_id is not None:
        payload["sup"] = str(support_session_id)
    token = jwt.encode(payload, key, algorithm=ALGORITHM, headers={"kid": kid})
    return token, expires_at


def decode_access_token(settings: Settings, token: str) -> AccessClaims:
    """Verify signature, kid, exp, iss, aud and claim shape. Raises UnauthenticatedError."""
    keys = settings.signing_keys()
    try:
        header = jwt.get_unverified_header(token)
        key = keys.get(str(header.get("kid")))
        if key is None or header.get("alg") != ALGORITHM:
            raise UnauthenticatedError("Invalid access token")
        payload = jwt.decode(
            token,
            key,
            algorithms=[ALGORITHM],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            leeway=_LEEWAY_SECONDS,
            options={"require": ["exp", "iat", "sub", "sid", "scope", "jti", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("Access token expired; refresh it") from exc
    except jwt.PyJWTError as exc:
        raise UnauthenticatedError("Invalid access token") from exc

    try:
        scope = TokenScope(payload["scope"])
        gid = payload.get("gid")
        gu = payload.get("gu")
        sup = payload.get("sup")
        claims = AccessClaims(
            user_id=uuid.UUID(payload["sub"]),
            session_id=uuid.UUID(payload["sid"]),
            scope=scope,
            gym_id=uuid.UUID(gid) if gid else None,
            gym_user_id=uuid.UUID(gu) if gu else None,
            expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=UTC),
            jti=str(payload["jti"]),
            support_session_id=uuid.UUID(sup) if sup else None,
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise UnauthenticatedError("Invalid access token") from exc
    if not _shape_ok(scope, claims.gym_id, claims.gym_user_id, claims.support_session_id):
        raise UnauthenticatedError("Invalid access token")
    return claims


def _shape_ok(
    scope: TokenScope,
    gym_id: uuid.UUID | None,
    gym_user_id: uuid.UUID | None,
    support_session_id: uuid.UUID | None,
) -> bool:
    """Tenant: gym + exactly one of (membership, support session). Others: none of them."""
    if scope != TokenScope.TENANT:
        return gym_id is None and gym_user_id is None and support_session_id is None
    return gym_id is not None and ((gym_user_id is None) != (support_session_id is None))


# --- Opaque secrets ------------------------------------------------------------------------


def new_secret() -> str:
    """256-bit random, URL-safe."""
    return secrets.token_urlsafe(32)


def digest(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def constant_time_equals(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


def split_scoped_token(token: str) -> tuple[uuid.UUID, str] | None:
    """Invitation tokens are ``<gym_id>.<secret>``: the gym id only selects which tenant to look
    in; the secret's hash must still match a row inside that tenant (RLS-scoped lookup)."""
    prefix, sep, secret = token.partition(".")
    if not sep or len(secret) < 32 or len(secret) > 128:
        return None
    try:
        return uuid.UUID(prefix), secret
    except ValueError:
        return None

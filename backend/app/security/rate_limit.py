"""Fixed-window rate limiting on Redis (API_DESIGN.md §7).

Fails OPEN when Redis is unavailable (logged): availability of login beats strict throttling,
and Nginx still applies its coarse edge limit. Identifiers are hashed before use in keys so
emails/phones never appear in Redis.
"""

import hashlib
import time
from dataclasses import dataclass

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import AppError

logger = structlog.stdlib.get_logger(__name__)


class RateLimitedError(AppError):
    status_code, code, title = 429, "RATE_LIMITED", "Too many requests"

    def __init__(self, retry_after: int, detail: str | None = None) -> None:
        super().__init__(detail or "Too many attempts. Try again later.")
        self.retry_after = max(1, retry_after)
        self.extra = {"retry_after": self.retry_after}
        self.headers = {"Retry-After": str(self.retry_after)}


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    max_hits: int
    window_seconds: int


def hash_identifier(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()[:32]


def _key(limit: Limit, subject: str) -> str:
    window = int(time.time()) // limit.window_seconds
    return f"fos:rl:{limit.name}:{subject}:{window}"


def _retry_after(limit: Limit) -> int:
    return limit.window_seconds - int(time.time()) % limit.window_seconds


class RateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def hit(self, limit: Limit, subject: str) -> None:
        """Count one hit; raise RateLimitedError if the window is exhausted."""
        key = _key(limit, subject)
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, limit.window_seconds + 1, nx=True)
                count, _ = await pipe.execute()
        except RedisError as exc:
            logger.warning("rate_limit_unavailable", limit=limit.name, error=type(exc).__name__)
            return
        if int(count) > limit.max_hits:
            raise RateLimitedError(_retry_after(limit))

    async def check(self, limit: Limit, subject: str) -> None:
        """Raise if exhausted, without counting (used to gate before expensive work)."""
        try:
            raw = await self._redis.get(_key(limit, subject))
        except RedisError as exc:
            logger.warning("rate_limit_unavailable", limit=limit.name, error=type(exc).__name__)
            return
        if raw is not None and int(raw) >= limit.max_hits:
            raise RateLimitedError(_retry_after(limit))

    async def reset(self, limit: Limit, subject: str) -> None:
        try:
            await self._redis.delete(_key(limit, subject))
        except RedisError:
            return


# Login: failures are counted per (IP, identifier) and per identifier; all attempts per IP.
LOGIN_IP_IDENTIFIER = Limit("login_ip_id", 5, 60)
LOGIN_IDENTIFIER = Limit("login_id", 20, 3600)
LOGIN_IP = Limit("login_ip", 30, 60)
PASSWORD_FORGOT_IP = Limit("pw_forgot_ip", 5, 60)
PASSWORD_FORGOT_IDENTIFIER = Limit("pw_forgot_id", 3, 3600)
PASSWORD_RESET_IP = Limit("pw_reset_ip", 10, 60)
INVITATION_ACCEPT_IP = Limit("invite_ip", 10, 60)
REFRESH_SESSION = Limit("refresh_sid", 30, 60)

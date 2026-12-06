"""Per-request context variables (request id; support session for audit attribution)."""

import uuid
from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def get_request_id() -> str | None:
    return _request_id.get()


def set_request_id(value: str | None) -> None:
    _request_id.set(value)


_support_session: ContextVar[uuid.UUID | None] = ContextVar("support_session", default=None)


def get_support_session() -> uuid.UUID | None:
    return _support_session.get()


def set_support_session(value: uuid.UUID | None) -> None:
    _support_session.set(value)

"""ID generation. UUIDv7: time-ordered (index-friendly) and non-enumerable (ADR-014)."""

import uuid

from uuid_utils.compat import uuid7


def new_id() -> uuid.UUID:
    return uuid7()

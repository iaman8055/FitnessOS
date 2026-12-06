"""Shared API primitives (pagination)."""

from pydantic import BaseModel, ConfigDict


class StrictModel(BaseModel):
    """Request bodies reject unknown fields, so a smuggled ``gym_id`` is a 422, never ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int

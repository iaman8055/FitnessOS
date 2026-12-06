import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.payments.models import GymSequence


async def next_value(s: AsyncSession, gym_id: uuid.UUID, name: str) -> int:
    """Gap-free per-gym counter. The row lock serialises concurrent callers until commit."""
    await s.execute(
        insert(GymSequence)
        .values(gym_id=gym_id, name=name, next_value=1)
        .on_conflict_do_nothing(index_elements=["gym_id", "name"])
    )
    row = await s.scalar(
        select(GymSequence)
        .where(GymSequence.gym_id == gym_id, GymSequence.name == name)
        .with_for_update()
    )
    assert row is not None
    value = row.next_value
    row.next_value = value + 1
    await s.flush()
    return value

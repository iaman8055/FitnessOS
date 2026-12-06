"""Rebuild peak-hour rollups from attendance records (backfill after migration 0012, or repair).

Runs through each gym's tenant transaction, so RLS applies exactly as at runtime.
Usage: python -m app.scripts.rebuild_attendance_stats [--gym <uuid>] [--days 400]
"""

import argparse
import asyncio
import uuid

from sqlalchemy import select

from app.core.config import get_settings
from app.core.resources import Resources
from app.modules.analytics.rollup import REBUILD_DAYS, rebuild_recent
from app.modules.tenants.models import Gym, GymStatus


async def _run(gym: uuid.UUID | None, days: int) -> None:
    res = Resources.create(get_settings())
    try:
        if gym is None:
            async with res.db.global_transaction() as s:
                gyms = list(await s.scalars(select(Gym.id).where(Gym.status != GymStatus.CLOSED)))
        else:
            gyms = [gym]
        for gym_id in gyms:
            n = await rebuild_recent(res, gym_id, days)
            print(f"rebuild_attendance_stats: gym {gym_id}: {n} day(s)")
    finally:
        await res.close()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gym", type=uuid.UUID, default=None)
    p.add_argument("--days", type=int, default=REBUILD_DAYS)
    a = p.parse_args()
    asyncio.run(_run(a.gym, a.days))


if __name__ == "__main__":
    main()

"""Find and cache the in-app tutorial video for every exercise (run once after setting the key).

Checks YOUTUBE_API_KEY first and prints Google's error if it's wrong, then looks up each active
exercise that has no video of its own. Results are cached in Redis for 30 days; members would
otherwise trigger each lookup on first open. Each lookup costs 100 of the 10,000 free daily quota
units, so about 100 exercises a day.

Usage:  uv run python -m app.scripts.warm_tutorials [--refresh]
    --refresh   forget cached results first (pick videos again)
"""

import argparse
import asyncio
import sys

import httpx
from sqlalchemy import select

import app.database.models  # noqa: F401  (register all tables)
from app.core.config import get_settings
from app.core.resources import Resources
from app.modules.workouts.models import Exercise
from app.modules.workouts.tutorials import _CACHE_KEY, _SEARCH, _lookup


async def _check_key(key: str) -> str | None:
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.get(
            _SEARCH,
            params={"key": key, "part": "id", "type": "video", "maxResults": 1, "q": "squat"},
        )
    if r.status_code == 200:
        return None
    try:
        return str(r.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return f"HTTP {r.status_code}"


async def _run(refresh: bool) -> int:
    settings = get_settings()
    if settings.youtube_api_key is None:
        print("YOUTUBE_API_KEY is not set in backend/.env", file=sys.stderr)
        return 1
    problem = await _check_key(settings.youtube_api_key.get_secret_value())
    if problem:
        print(f"The YouTube API rejected the key: {problem}", file=sys.stderr)
        print("Check that YouTube Data API v3 is enabled for the key's project.", file=sys.stderr)
        return 1

    res = Resources.create(settings)
    found = missing = 0
    try:
        async with res.platform_db.sessionmaker() as s:  # all gyms' exercises (platform role)
            exercises = list(
                await s.scalars(
                    select(Exercise)
                    .where(Exercise.status == "active", Exercise.video_url.is_(None))
                    .order_by(Exercise.gym_id.is_not(None), Exercise.name)
                )
            )
        for ex in exercises:
            if refresh:
                await res.redis.delete(_CACHE_KEY.format(ex.id))
            video = await _lookup(res, ex)
            if video:
                found += 1
                print(f"  ok   {ex.name:<34} {video['title']}  [{video['channel']}]")
            else:
                missing += 1
                print(f"  --   {ex.name:<34} no video found")
    finally:
        await res.close()
    print(f"\n{found} exercises have an in-app video, {missing} without.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="pick videos again")
    return asyncio.run(_run(parser.parse_args().refresh))


if __name__ == "__main__":
    raise SystemExit(main())

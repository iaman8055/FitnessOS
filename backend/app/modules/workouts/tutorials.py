"""Exercise tutorials for the member app: how-to steps plus a video.

Video, first match wins:
1. the exercise's own ``video_url`` (set by the gym on its custom exercises);
2. with ``YOUTUBE_API_KEY``: the top embeddable YouTube tutorial for the exercise, looked up once
   and cached in Redis (shared by every gym, since the library is shared);
3. none: the app shows a YouTube search link (``search_url``), which is always returned.
"""

import contextlib
import json
import re
import uuid
from typing import Any
from urllib.parse import quote_plus

import httpx
import structlog
from redis.exceptions import RedisError

from app.core.errors import NotFoundError
from app.core.resources import Resources
from app.modules.workouts.models import Exercise
from app.security.context import RequestContext

logger = structlog.stdlib.get_logger(__name__)

_YT_ID = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/)|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})"
)
_CACHE_KEY = "fos:yt:tutorial:v1:{}"
_CACHE_HIT_TTL = 30 * 86_400
_CACHE_MISS_TTL = 86_400  # retry a failed or empty lookup after a day
_SEARCH = "https://www.googleapis.com/youtube/v3/search"


def youtube_id(url: str | None) -> str | None:
    match = _YT_ID.search(url or "")
    return match.group(1) if match else None


def search_url(name: str) -> str:
    query = quote_plus(f"how to do {name} proper form")
    return f"https://www.youtube.com/results?search_query={query}"


def _video(video_id: str, title: str | None, channel: str | None, source: str) -> dict[str, Any]:
    return {
        "provider": "youtube",
        "source": source,
        "video_id": video_id,
        # Privacy-enhanced mode: no YouTube cookies until the member presses play.
        "embed_url": f"https://www.youtube-nocookie.com/embed/{video_id}?rel=0&modestbranding=1",
        "watch_url": f"https://www.youtube.com/watch?v={video_id}",
        "thumbnail_url": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        "title": title,
        "channel": channel,
    }


async def _lookup(res: Resources, exercise: Exercise) -> dict[str, Any] | None:
    key = res.settings.youtube_api_key
    if key is None:
        return None
    cache_key = _CACHE_KEY.format(exercise.id)
    try:
        cached = await res.redis.get(cache_key)
        if cached is not None:
            data: dict[str, Any] | None = json.loads(cached) or None
            return data
    except (RedisError, ValueError):
        pass

    found: dict[str, Any] | None = None
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(
                _SEARCH,
                params={
                    "key": key.get_secret_value(),
                    "part": "snippet",
                    "type": "video",
                    "maxResults": 5,
                    "q": f"how to do {exercise.name} proper form tutorial",
                    "videoEmbeddable": "true",
                    "safeSearch": "strict",
                    "relevanceLanguage": "en",
                },
            )
        if r.status_code == 200:
            for item in r.json().get("items", []):
                vid = (item.get("id") or {}).get("videoId")
                if vid:
                    sn = item.get("snippet") or {}
                    found = _video(vid, sn.get("title"), sn.get("channelTitle"), "youtube_search")
                    break
        else:
            # Quota exhausted or a bad key: log, and don't cache, so a fixed key works at once.
            logger.warning("youtube_lookup_failed", status=r.status_code, detail=r.text[:200])
            return None
    except httpx.HTTPError as exc:
        logger.warning("youtube_lookup_failed", error=type(exc).__name__)
        return None  # transient: don't cache, try again next time

    with contextlib.suppress(RedisError):
        await res.redis.set(
            cache_key,
            json.dumps(found or {}),
            ex=_CACHE_HIT_TTL if found else _CACHE_MISS_TTL,
        )
    return found


async def exercise_tutorial(
    res: Resources, ctx: RequestContext, exercise_id: uuid.UUID
) -> dict[str, Any]:
    # RLS shows the global library plus this gym's own exercises.
    async with res.db.tenant_transaction(ctx.tenant_id) as s:
        exercise = await s.get(Exercise, exercise_id)
        if exercise is None or exercise.status != "active":
            raise NotFoundError("Exercise not found")

    video: dict[str, Any] | None = None
    if exercise.video_url:
        vid = youtube_id(exercise.video_url)
        video = (
            _video(vid, None, None, "gym")
            if vid
            else {
                "provider": "link",
                "source": "gym",
                "video_id": None,
                "embed_url": None,
                "watch_url": exercise.video_url,
                "thumbnail_url": None,
                "title": None,
                "channel": None,
            }
        )
    if video is None:
        video = await _lookup(res, exercise)

    return {
        "exercise_id": exercise.id,
        "name": exercise.name,
        "category": exercise.category,
        "difficulty": exercise.difficulty,
        "primary_muscle": exercise.primary_muscle,
        "secondary_muscles": list(exercise.secondary_muscles),
        "equipment": list(exercise.equipment),
        "is_unilateral": exercise.is_unilateral,
        "instructions": list(exercise.instructions),
        "video": video,
        "search_url": search_url(exercise.name),
    }

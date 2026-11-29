"""Process-wide infrastructure clients, created in the app lifespan and shared via app.state."""

from dataclasses import dataclass

from fastapi import Request
from redis.asyncio import Redis

from app.core.config import Settings
from app.database.session import Database
from app.integrations.storage.s3 import ObjectStorage


@dataclass(slots=True)
class Resources:
    settings: Settings
    db: Database
    redis: Redis
    storage: ObjectStorage

    @classmethod
    def create(cls, settings: Settings) -> "Resources":
        return cls(
            settings=settings,
            db=Database(settings),
            redis=Redis.from_url(
                settings.redis_url.get_secret_value(),
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=3,
            ),
            storage=ObjectStorage(settings),
        )

    async def close(self) -> None:
        await self.db.dispose()
        await self.redis.aclose()


def get_resources(request: Request) -> Resources:
    resources: Resources = request.app.state.resources
    return resources

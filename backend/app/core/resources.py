"""Process-wide infrastructure clients, created in the app lifespan and shared via app.state."""

from dataclasses import dataclass

from fastapi import Request
from redis.asyncio import Redis

from app.core.config import Settings
from app.database.session import Database, PlatformDatabase
from app.integrations.ai.base import LLMProvider, build_llm_provider
from app.integrations.email.base import EmailSender, build_email_sender
from app.integrations.push.webpush import PushSender, build_push_sender
from app.integrations.storage.s3 import ObjectStorage
from app.integrations.whatsapp.base import WhatsAppClient, build_whatsapp_client


@dataclass(slots=True)
class Resources:
    settings: Settings
    db: Database
    platform_db: PlatformDatabase
    redis: Redis
    storage: ObjectStorage
    email: EmailSender
    ai: LLMProvider
    whatsapp: WhatsAppClient
    push: PushSender | None

    @classmethod
    def create(cls, settings: Settings) -> "Resources":
        return cls(
            settings=settings,
            db=Database(settings),
            platform_db=PlatformDatabase(settings),
            redis=Redis.from_url(
                settings.redis_url.get_secret_value(),
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=3,
            ),
            storage=ObjectStorage(settings),
            email=build_email_sender(settings),
            ai=build_llm_provider(settings),
            whatsapp=build_whatsapp_client(settings),
            push=build_push_sender(settings),
        )

    async def close(self) -> None:
        await self.db.dispose()
        await self.platform_db.dispose()
        await self.redis.aclose()


def get_resources(request: Request) -> Resources:
    resources: Resources = request.app.state.resources
    return resources

"""Gym branding: a stable logo URL for the apps, and server-side logo upload for platform admins.

The logo URL (``/api/v1/gyms/{id}/logo?v=<file id>``) never expires: it redirects to a short-lived
presigned storage URL on every request, so it can live in ``/auth/me`` and be cached by browsers
(the ``v`` parameter changes when the logo does). A logo is branding, shown wherever the gym is,
so the endpoint is public; it reveals nothing but the image of the gym whose id is asked for.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationFailedError
from app.core.ids import new_id
from app.core.resources import Resources, get_resources
from app.modules.audit import service as audit
from app.modules.files.models import FilePurpose, FileStatus, StoredFile
from app.modules.files.service import _EXT, POLICIES, _sniff_ok
from app.modules.tenants.models import Gym

router = APIRouter(tags=["branding"])


def logo_url(gym: Gym) -> str | None:
    if gym.logo_file_id is None:
        return None
    return f"{get_settings().api_prefix}/gyms/{gym.id}/logo?v={gym.logo_file_id}"


@router.get("/{gym_id}/logo", include_in_schema=True, response_class=RedirectResponse)
async def gym_logo(
    gym_id: uuid.UUID, res: Annotated[Resources, Depends(get_resources)]
) -> RedirectResponse:
    """The gym's logo image (redirects to storage). 404 if the gym has none."""
    async with res.db.tenant_transaction(gym_id) as s:
        key = await s.scalar(
            select(StoredFile.object_key)
            .join(Gym, Gym.logo_file_id == StoredFile.id)
            .where(Gym.id == gym_id, StoredFile.status == FileStatus.READY)
        )
    if key is None:
        raise NotFoundError("This gym has no logo")
    url = res.storage.presign_get(key, expires=3600)
    # Browsers may reuse the redirect for a while; the ?v= cache-buster handles logo changes.
    return RedirectResponse(url, status_code=302, headers={"Cache-Control": "private, max-age=900"})


async def store_logo(
    res: Resources,
    *,
    gym_id: uuid.UUID,
    data: bytes,
    content_type: str,
    actor_user_id: uuid.UUID,
    ip: str | None,
) -> None:
    """Validate, store and set a logo uploaded through the API (platform admin)."""
    policy = POLICIES[FilePurpose.GYM_LOGO]
    content_type = content_type.split(";")[0].strip().lower()
    if content_type not in policy.content_types:
        raise ValidationFailedError(
            "The logo must be a PNG, JPEG or WebP image", field="content_type"
        )
    limit = min(policy.max_bytes, res.settings.max_upload_bytes)
    if not data:
        raise ValidationFailedError("The file is empty", field="file")
    if len(data) > limit:
        raise ValidationFailedError(f"The logo must be {limit // 1024} KB or smaller", field="file")
    if not _sniff_ok(content_type, data[:16]):
        raise ValidationFailedError("The file isn't a valid image of that type", field="file")

    file_id = new_id()
    key = f"gyms/{gym_id}/{FilePurpose.GYM_LOGO}/{file_id}.{_EXT[content_type]}"
    async with res.db.tenant_transaction(gym_id) as s:
        gym = await s.get(Gym, gym_id, with_for_update=True)
        if gym is None:
            raise NotFoundError("Gym not found")
    await res.storage.put(key, data, content_type=content_type)
    async with res.db.tenant_transaction(gym_id) as s:
        s.add(
            StoredFile(
                id=file_id,
                gym_id=gym_id,
                purpose=FilePurpose.GYM_LOGO,
                object_key=key,
                content_type=content_type,
                size_bytes=len(data),
                original_name=None,
                uploaded_by=actor_user_id,
                status=FileStatus.READY,
            )
        )
        await s.flush()
        gym = await s.get_one(Gym, gym_id, with_for_update=True)
        gym.logo_file_id = file_id
        await audit.record(
            s,
            "platform.gym_logo_updated",
            gym_id=gym_id,
            actor_user_id=actor_user_id,
            entity_type="gym",
            entity_id=gym_id,
            changes={"logo_file_id": str(file_id)},
            ip=ip,
        )


async def clear_logo(
    res: Resources, *, gym_id: uuid.UUID, actor_user_id: uuid.UUID, ip: str | None
) -> None:
    async with res.db.tenant_transaction(gym_id) as s:
        gym = await s.get(Gym, gym_id, with_for_update=True)
        if gym is None:
            raise NotFoundError("Gym not found")
        gym.logo_file_id = None
        await audit.record(
            s,
            "platform.gym_logo_updated",
            gym_id=gym_id,
            actor_user_id=actor_user_id,
            entity_type="gym",
            entity_id=gym_id,
            changes={"logo_file_id": None},
            ip=ip,
        )

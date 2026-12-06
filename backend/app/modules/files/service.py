"""Upload flow (SECURITY.md §6):

1. ``create_intent``: validate purpose/type/size, insert ``pending`` row, return a presigned PUT
   bound to the exact Content-Type and Content-Length.
2. Browser PUTs the bytes straight to the private bucket.
3. ``complete``: HEAD the object (size + type must match), sniff magic bytes, mark ``ready``.
   Anything that doesn't match is deleted and the row marked ``rejected``.
4. ``download_url``: presigned GET (≤5 min) issued only after the caller passed a permission
   check on the owning record.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select

from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.ids import new_id
from app.core.resources import Resources
from app.integrations.storage.s3 import ObjectNotFoundError
from app.modules.files.models import FilePurpose, FileStatus, StoredFile
from app.modules.gyms.permissions import GYM_MANAGE
from app.security.context import RequestContext


@dataclass(frozen=True, slots=True)
class PurposePolicy:
    content_types: frozenset[str]
    max_bytes: int
    upload_permission: str
    # None = any signed-in user of the gym may view (e.g. branding).
    view_permission: str | None


POLICIES: dict[str, PurposePolicy] = {
    FilePurpose.GYM_LOGO: PurposePolicy(
        content_types=frozenset({"image/png", "image/jpeg", "image/webp"}),
        max_bytes=2 * 1024 * 1024,
        upload_permission=GYM_MANAGE,
        view_permission=None,
    ),
}

_MAGIC: dict[str, tuple[bytes, ...]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
}

_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def _sniff_ok(content_type: str, head: bytes) -> bool:
    if content_type == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return any(head.startswith(m) for m in _MAGIC.get(content_type, ()))


@dataclass(frozen=True, slots=True)
class UploadIntent:
    file: StoredFile
    upload_url: str
    headers: dict[str, str]


class FileService:
    def __init__(self, res: Resources) -> None:
        self.res = res

    @staticmethod
    def policy(purpose: str) -> PurposePolicy:
        policy = POLICIES.get(purpose)
        if policy is None:
            raise ValidationFailedError("Unknown upload purpose", field="purpose")
        return policy

    async def create_intent(
        self,
        ctx: RequestContext,
        *,
        purpose: str,
        content_type: str,
        size_bytes: int,
        filename: str | None,
    ) -> UploadIntent:
        policy = self.policy(purpose)
        if not ctx.has(policy.upload_permission):
            raise ForbiddenError("You don't have permission to upload this file")
        if content_type not in policy.content_types:
            raise ValidationFailedError(
                f"Allowed types: {', '.join(sorted(policy.content_types))}", field="content_type"
            )
        limit = min(policy.max_bytes, self.res.settings.max_upload_bytes)
        if size_bytes > limit:
            raise ValidationFailedError(
                f"File is too large (max {limit // 1024} KB)", field="size_bytes"
            )
        gym_id = ctx.tenant_id
        file_id = new_id()
        key = f"gyms/{gym_id}/{purpose}/{file_id}.{_EXT.get(content_type, 'bin')}"
        async with self.res.db.tenant_transaction(gym_id) as s:
            row = StoredFile(
                id=file_id,
                gym_id=gym_id,
                purpose=purpose,
                object_key=key,
                content_type=content_type,
                size_bytes=size_bytes,
                original_name=(filename or "")[:255] or None,
                uploaded_by=ctx.user_id,
            )
            s.add(row)
            await s.flush()
        url = self.res.storage.presign_put(key, content_type=content_type, size=size_bytes)
        return UploadIntent(
            file=row,
            upload_url=url,
            headers={"Content-Type": content_type},
        )

    async def _get(self, ctx: RequestContext, file_id: uuid.UUID) -> StoredFile:
        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            row: StoredFile | None = await s.scalar(
                select(StoredFile).where(
                    StoredFile.id == file_id, StoredFile.gym_id == ctx.tenant_id
                )
            )
        if row is None:
            raise NotFoundError("File not found")
        return row

    async def complete(self, ctx: RequestContext, file_id: uuid.UUID) -> StoredFile:
        row = await self._get(ctx, file_id)
        policy = self.policy(row.purpose)
        if row.uploaded_by != ctx.user_id and not ctx.has(policy.upload_permission):
            raise NotFoundError("File not found")
        if row.status == FileStatus.READY:
            return row
        if row.status == FileStatus.REJECTED:
            raise ConflictError("This upload was rejected; start a new one", code="FILE_REJECTED")

        storage = self.res.storage
        reason: str | None = None
        try:
            size, stored_type = await storage.head(row.object_key)
            if size != row.size_bytes or stored_type.split(";")[0] != row.content_type:
                reason = "size or type does not match the upload request"
            elif not _sniff_ok(row.content_type, await storage.read_prefix(row.object_key)):
                reason = "file contents don't match the declared type"
        except ObjectNotFoundError as exc:
            raise ConflictError(
                "The file hasn't been uploaded yet", code="UPLOAD_INCOMPLETE"
            ) from exc

        async with self.res.db.tenant_transaction(ctx.tenant_id) as s:
            fresh = await s.get_one(StoredFile, row.id, with_for_update=True)
            fresh.status = FileStatus.REJECTED if reason else FileStatus.READY
        if reason:
            await storage.delete(row.object_key)
            raise ValidationFailedError(f"Upload rejected: {reason}", code="FILE_REJECTED")
        return fresh

    async def download_url(self, ctx: RequestContext, file_id: uuid.UUID) -> tuple[str, int]:
        row = await self._get(ctx, file_id)
        policy = self.policy(row.purpose)
        if row.status != FileStatus.READY:
            raise NotFoundError("File not found")
        if policy.view_permission and not ctx.has(policy.view_permission):
            raise NotFoundError("File not found")
        expires = 300
        return self.res.storage.presign_get(row.object_key, expires=expires), expires

    async def require_ready(
        self, ctx: RequestContext, file_id: uuid.UUID, purpose: str
    ) -> StoredFile:
        row = await self._get(ctx, file_id)
        if row.purpose != purpose or row.status != FileStatus.READY:
            raise ValidationFailedError("Upload the file and complete it first", field="file_id")
        return row

    def url_for(self, row: StoredFile) -> str:
        return self.res.storage.presign_get(row.object_key, expires=300)

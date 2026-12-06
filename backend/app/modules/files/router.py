import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from app.core.resources import Resources, get_resources
from app.modules.files.models import StoredFile
from app.modules.files.service import FileService
from app.modules.gyms.permissions import GYM_MANAGE
from app.schemas import StrictModel
from app.security.context import RequestContext, require_permission, tenant_user

router = APIRouter(tags=["files"])
Res = Annotated[Resources, Depends(get_resources)]
# The only purpose today (gym_logo) needs gym.manage; FileService re-checks per purpose.
Uploader = Annotated[RequestContext, Depends(require_permission(GYM_MANAGE))]
Viewer = Annotated[RequestContext, Depends(tenant_user)]


class UploadIntentRequest(StrictModel):
    purpose: Literal["gym_logo"]
    content_type: str = Field(max_length=64)
    size_bytes: int = Field(gt=0)
    filename: str | None = Field(default=None, max_length=255)


class FileOut(BaseModel):
    id: uuid.UUID
    purpose: str
    content_type: str
    size_bytes: int
    status: Literal["pending", "ready", "rejected"]
    original_name: str | None
    created_at: datetime

    @classmethod
    def of(cls, f: StoredFile) -> "FileOut":
        return cls.model_validate(f, from_attributes=True)


class UploadIntentOut(BaseModel):
    file: FileOut
    upload_url: str
    method: Literal["PUT"] = "PUT"
    headers: dict[str, str]


class FileUrlOut(BaseModel):
    url: str
    expires_in: int


@router.post("/upload-intents", response_model=UploadIntentOut, status_code=status.HTTP_201_CREATED)
async def create_upload_intent(
    body: UploadIntentRequest, ctx: Uploader, res: Res
) -> UploadIntentOut:
    intent = await FileService(res).create_intent(
        ctx,
        purpose=body.purpose,
        content_type=body.content_type,
        size_bytes=body.size_bytes,
        filename=body.filename,
    )
    return UploadIntentOut(
        file=FileOut.of(intent.file), upload_url=intent.upload_url, headers=intent.headers
    )


@router.post("/{file_id}/complete", response_model=FileOut)
async def complete_upload(file_id: uuid.UUID, ctx: Uploader, res: Res) -> FileOut:
    return FileOut.of(await FileService(res).complete(ctx, file_id))


@router.get("/{file_id}/url", response_model=FileUrlOut)
async def file_url(file_id: uuid.UUID, ctx: Viewer, res: Res) -> FileUrlOut:
    url, expires = await FileService(res).download_url(ctx, file_id)
    return FileUrlOut(url=url, expires_in=expires)

"""S3-compatible object storage client (RustFS in development; R2/B2/S3 in production).

Two clients: one for server-side calls (``S3_ENDPOINT_URL``, e.g. the Docker hostname) and one
used only to *sign* browser URLs (``S3_PUBLIC_ENDPOINT_URL``, reachable from the browser).
SigV4 signs the host, so a URL signed for ``storage:9000`` can't be used from ``localhost:9000``.
"""

from typing import TYPE_CHECKING, Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


def _client(settings: Settings, endpoint: str | None) -> "S3Client":
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=settings.s3_region,
        aws_access_key_id=(
            settings.s3_access_key.get_secret_value() if settings.s3_access_key else None
        ),
        aws_secret_access_key=(
            settings.s3_secret_key.get_secret_value() if settings.s3_secret_key else None
        ),
        config=Config(
            signature_version="s3v4",
            connect_timeout=3,
            read_timeout=5,
            retries={"max_attempts": 1},
            s3={"addressing_style": "path"},
        ),
    )


class ObjectNotFoundError(Exception):
    pass


class ObjectStorage:
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.s3_bucket
        self._client: S3Client = _client(settings, settings.s3_endpoint_url)
        public = settings.s3_public_endpoint_url or settings.s3_endpoint_url
        self._signer: S3Client = (
            self._client if public == settings.s3_endpoint_url else _client(settings, public)
        )

    async def ping(self) -> None:
        await run_in_threadpool(self._client.head_bucket, Bucket=self.bucket)

    def presign_put(self, key: str, *, content_type: str, size: int, expires: int = 600) -> str:
        """Upload URL bound to exact Content-Type and Content-Length (both are signed)."""
        return self._signer.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": size,
            },
            ExpiresIn=expires,
        )

    def presign_get(
        self,
        key: str,
        *,
        expires: int = 300,
        filename: str | None = None,
        attachment: bool = False,
    ) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
        if filename:
            kind = "attachment" if attachment else "inline"
            params["ResponseContentDisposition"] = f'{kind}; filename="{filename}"'
        return self._signer.generate_presigned_url("get_object", Params=params, ExpiresIn=expires)

    async def head(self, key: str) -> tuple[int, str]:
        """(size, content_type) of a stored object."""
        try:
            meta = await run_in_threadpool(self._client.head_object, Bucket=self.bucket, Key=key)
        except ClientError as exc:
            raise ObjectNotFoundError(key) from exc
        return int(meta["ContentLength"]), str(meta.get("ContentType", ""))

    async def read_prefix(self, key: str, length: int = 16) -> bytes:
        try:
            obj = await run_in_threadpool(
                self._client.get_object, Bucket=self.bucket, Key=key, Range=f"bytes=0-{length - 1}"
            )
        except ClientError as exc:
            raise ObjectNotFoundError(key) from exc
        body = obj["Body"]
        try:
            data: bytes = await run_in_threadpool(body.read)
        finally:
            body.close()
        return data

    async def put(self, key: str, data: bytes, *, content_type: str) -> None:
        """Server-side upload of a generated file (report exports)."""
        await run_in_threadpool(
            self._client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    async def delete(self, key: str) -> None:
        await run_in_threadpool(self._client.delete_object, Bucket=self.bucket, Key=key)

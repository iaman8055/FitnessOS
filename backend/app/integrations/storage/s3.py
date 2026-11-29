"""S3-compatible object storage client (MinIO in development; R2/B2/S3 in production)."""

import boto3
from botocore.config import Config
from mypy_boto3_s3 import S3Client
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings


class ObjectStorage:
    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.s3_bucket
        self._client: S3Client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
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

    async def ping(self) -> None:
        await run_in_threadpool(self._client.head_bucket, Bucket=self.bucket)

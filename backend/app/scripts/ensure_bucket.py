"""Create the object-storage bucket if missing (development/test convenience).

Production buckets are provisioned outside the app (R2/B2/S3 console or IaC); this script
refuses to run there so the app never needs bucket-creation rights in production.
Usage: python -m app.scripts.ensure_bucket
"""

import sys

from botocore.exceptions import ClientError

from app.core.config import get_settings
from app.integrations.storage.s3 import ObjectStorage


def main() -> int:
    settings = get_settings()
    if settings.is_production:
        print("ensure_bucket: refusing to run in production", file=sys.stderr)
        return 1
    storage = ObjectStorage(settings)
    client = storage._client
    try:
        client.head_bucket(Bucket=storage.bucket)
        print(f"ensure_bucket: '{storage.bucket}' already exists")
    except ClientError:
        client.create_bucket(Bucket=storage.bucket)
        print(f"ensure_bucket: created '{storage.bucket}'")
    # Browsers upload straight to storage with presigned PUTs, so the app origin needs CORS.
    try:
        client.put_bucket_cors(
            Bucket=storage.bucket,
            CORSConfiguration={
                "CORSRules": [
                    {
                        "AllowedOrigins": [settings.public_app_url, "http://localhost:3000"],
                        "AllowedMethods": ["PUT", "GET"],
                        "AllowedHeaders": ["content-type", "content-length"],
                        "MaxAgeSeconds": 3600,
                    }
                ]
            },
        )
        print("ensure_bucket: CORS configured")
    except ClientError as exc:
        print(f"ensure_bucket: CORS not configured ({exc.response['Error'].get('Code')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

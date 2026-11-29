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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

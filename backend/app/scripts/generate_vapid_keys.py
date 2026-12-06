"""Print a new VAPID key pair for Web Push (put them in the environment, never in git).

Usage: python -m app.scripts.generate_vapid_keys
"""

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def main() -> int:
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    print(f"WEBPUSH_VAPID_PUBLIC_KEY={_b64(public)}")
    print(f"WEBPUSH_VAPID_PRIVATE_KEY={_b64(private)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

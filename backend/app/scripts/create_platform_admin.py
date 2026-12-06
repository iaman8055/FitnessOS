"""Create (or promote) a platform administrator. Works in every environment.

Usage:
  python -m app.scripts.create_platform_admin --email admin@example.com --name "Ops Admin"
The password is read from FOS_ADMIN_PASSWORD or prompted (never passed as an argument, so it
stays out of shell history and process lists).
"""

import argparse
import asyncio
import getpass
import os
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.identifiers import normalize_email
from app.database.session import Database
from app.modules.auth.models import User
from app.security.passwords import PasswordPolicyError, check_policy, hash_password


async def run(email: str, name: str, password: str) -> str:
    db = Database(get_settings())
    try:
        async with db.global_transaction() as s:
            user = await s.scalar(select(User).where(User.email == email))
            if user is None:
                s.add(
                    User(
                        email=email,
                        full_name=name,
                        password_hash=await hash_password(password),
                        is_platform_admin=True,
                    )
                )
                return "created"
            user.is_platform_admin = True
            user.password_hash = await hash_password(password)
            return "promoted"
    finally:
        await db.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    email = normalize_email(args.email)
    if email is None:
        print("Invalid email", file=sys.stderr)
        return 2
    password = os.environ.get("FOS_ADMIN_PASSWORD") or getpass.getpass("Password: ")
    try:
        check_policy(password, identifiers=(email, args.name))
    except PasswordPolicyError as exc:
        print(f"Password rejected: {exc}", file=sys.stderr)
        return 2
    print(f"create_platform_admin: {asyncio.run(run(email, args.name, password))} {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

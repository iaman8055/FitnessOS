"""Write the OpenAPI schema to stdout or a file, without needing running infrastructure.

Usage: python -m app.scripts.export_openapi [output.json]
The frontend generates its typed client from this file (`pnpm typegen`), and CI fails when the
committed schema is out of date.
"""

import json
import os
import sys

# Building the app needs settings, but not live connections: placeholders are enough.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://schema:export@localhost/none")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("JWT_KEYS", "export:schema-export-placeholder-key-not-a-secret")
os.environ["DOCS_ENABLED"] = "true"

from app.main import create_app


def main() -> int:
    schema = create_app().openapi()
    text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

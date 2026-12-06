"""Mirror the permission keys declared in code into ``permission_catalog`` (idempotent).

Runs after migrations in every environment (the Compose ``migrate`` service, deploys).
Keys removed from code are deleted; ``role_permissions`` rows using them cascade away.
Usage: python -m app.scripts.sync_catalog
"""

import asyncio

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.database.session import Database
from app.modules.staff.models import PermissionCatalogEntry
from app.security.permissions import catalog


async def sync_features(db: Database) -> int:
    from app.modules.subscriptions.catalog import CATALOG
    from app.modules.subscriptions.models import Feature

    async with db.global_transaction() as s:
        stmt = insert(Feature).values(
            [
                {
                    "key": f.key.value,
                    "name": f.name,
                    "description": f.description,
                    "kind": f.kind.value,
                    "unit": f.unit,
                    "sort_order": i,
                }
                for i, f in enumerate(CATALOG)
            ]
        )
        await s.execute(
            stmt.on_conflict_do_update(
                index_elements=[Feature.key],
                set_={
                    "name": stmt.excluded.name,
                    "description": stmt.excluded.description,
                    "kind": stmt.excluded.kind,
                    "unit": stmt.excluded.unit,
                    "sort_order": stmt.excluded.sort_order,
                },
            )
        )
        await s.execute(delete(Feature).where(Feature.key.not_in([f.key.value for f in CATALOG])))
    return len(CATALOG)


async def sync(db: Database) -> int:
    perms = catalog()
    async with db.global_transaction() as s:
        if perms:
            stmt = insert(PermissionCatalogEntry).values(
                [
                    {"key": p.key, "module": p.module, "description": p.description}
                    for p in perms.values()
                ]
            )
            await s.execute(
                stmt.on_conflict_do_update(
                    index_elements=[PermissionCatalogEntry.key],
                    set_={
                        "module": stmt.excluded.module,
                        "description": stmt.excluded.description,
                        "updated_at": func.now(),
                    },
                )
            )
        await s.execute(
            delete(PermissionCatalogEntry).where(PermissionCatalogEntry.key.not_in(list(perms)))
        )
    return len(perms)


async def _main() -> None:
    db = Database(get_settings())
    try:
        count = await sync(db)
        features = await sync_features(db)
        print(f"sync_catalog: {count} permission keys, {features} features")
    finally:
        await db.dispose()


if __name__ == "__main__":
    asyncio.run(_main())

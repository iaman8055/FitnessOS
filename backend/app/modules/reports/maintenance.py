"""Export housekeeping (every 5 minutes): re-send queued jobs whose message was lost, fail jobs
stuck running, delete expired files. Spans every gym, so it uses the platform role (ADR-040)."""

from datetime import timedelta

import structlog
from sqlalchemy import delete, select, update

from app.core.clock import utcnow
from app.core.resources import Resources
from app.modules.reports.models import ReportExport

logger = structlog.stdlib.get_logger(__name__)

REQUEUE_AFTER = timedelta(minutes=3)
STUCK_AFTER = timedelta(minutes=15)
KEEP_ROWS = timedelta(days=30)


async def maintain(res: Resources) -> dict[str, int]:
    from app.modules.reports.service import ReportService

    now = utcnow()
    out = {"requeued": 0, "stuck": 0, "expired": 0, "purged": 0}
    async with res.platform_db.global_transaction() as s:
        waiting = list(
            (
                await s.execute(
                    select(ReportExport.id, ReportExport.gym_id).where(
                        ReportExport.status == "queued",
                        ReportExport.created_at < now - REQUEUE_AFTER,
                        ReportExport.created_at > now - timedelta(hours=6),
                    )
                )
            )
            .tuples()
            .all()
        )
        stuck = await s.execute(
            update(ReportExport)
            .where(ReportExport.status == "running", ReportExport.started_at < now - STUCK_AFTER)
            .values(
                status="failed",
                error="The export took too long. Narrow the filters.",
                finished_at=now,
            )
        )
        out["stuck"] = int(stuck.rowcount or 0)  # type: ignore[attr-defined]
        old_queued = await s.execute(
            update(ReportExport)
            .where(
                ReportExport.status == "queued",
                ReportExport.created_at <= now - timedelta(hours=6),
            )
            .values(status="failed", error="The export was never started.", finished_at=now)
        )
        out["stuck"] += int(old_queued.rowcount or 0)  # type: ignore[attr-defined]
        expired = list(
            await s.scalars(
                select(ReportExport).where(
                    ReportExport.status == "ready", ReportExport.expires_at < now
                )
            )
        )
        for e in expired:
            if e.object_key:
                try:
                    await res.storage.delete(e.object_key)
                except Exception:
                    logger.warning("report_export_delete_failed", export_id=str(e.id))
                    continue
            e.status, e.object_key = "expired", None
            out["expired"] += 1
        purged = await s.execute(
            delete(ReportExport).where(
                ReportExport.created_at < now - KEEP_ROWS,
                ReportExport.status.in_(("failed", "expired")),
            )
        )
        out["purged"] = int(purged.rowcount or 0)  # type: ignore[attr-defined]
    svc = ReportService(res)
    for export_id, gym_id in waiting:
        await svc._enqueue(export_id, gym_id)
        out["requeued"] += 1
    return out

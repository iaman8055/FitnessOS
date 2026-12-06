"""Where punches come from. Each source returns new punches since its last cursor.

- ``zk_tcp``: ZKTeco/eSSL devices over TCP 4370 via pyzk. **Not validated with hardware yet**
  (docs/DEVICE_COMPATIBILITY.md); behaviour varies by firmware.
- ``csv_folder``: reads CSV exports dropped into a folder (works with any device or vendor
  software that can export attendance logs). Processed files are moved to ``done/``.
"""

import csv
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar, Protocol

from fos_agent.buffer import Buffer
from fos_agent.config import DeviceConfig

FMT = "%Y-%m-%d %H:%M:%S"


class Source(Protocol):
    def pull(self) -> list[dict[str, Any]]: ...


def _event(
    device_id: str, ref: str, at: datetime, direction: str = "unknown", **raw: Any
) -> dict[str, Any]:
    return {
        "device_id": device_id,
        "device_user_ref": str(ref).strip(),
        "punched_at": at.strftime(FMT) if at.tzinfo is None else at.isoformat(),
        "direction": direction if direction in ("in", "out") else "unknown",
        "verify_mode": raw.pop("verify_mode", None),
        "raw": raw or None,
    }


class ZkTcpSource:
    _STATUS: ClassVar[dict[int, str]] = {0: "in", 1: "out", 2: "out", 3: "in", 4: "in", 5: "out"}

    def __init__(self, dev: DeviceConfig, buffer: Buffer) -> None:
        self.dev, self.buffer = dev, buffer
        self.cursor_key = f"zk_cursor:{dev.device_id}"

    def pull(self) -> list[dict[str, Any]]:
        try:
            from zk import ZK  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError('zk_tcp needs: pip install "fos-agent[zk]"') from exc
        o = self.dev.options
        zk = ZK(
            o["host"], port=int(o.get("port", 4370)), timeout=10, password=int(o.get("password", 0))
        )
        conn = zk.connect()
        try:
            records = conn.get_attendance()
        finally:
            conn.disconnect()
        last = self.buffer.get(self.cursor_key)
        cutoff = datetime.strptime(last, FMT) if last else None
        events, newest = [], cutoff
        for r in records:
            if cutoff and r.timestamp <= cutoff:
                continue
            events.append(
                _event(
                    self.dev.device_id,
                    r.user_id,
                    r.timestamp,
                    self._STATUS.get(int(r.punch or 0), "unknown"),
                    verify_mode=str(r.status),
                    punch=r.punch,
                )
            )
            newest = r.timestamp if newest is None or r.timestamp > newest else newest
        if newest is not None:
            self.buffer.set(self.cursor_key, newest.strftime(FMT))
        return events


class CsvFolderSource:
    def __init__(self, dev: DeviceConfig, buffer: Buffer) -> None:
        self.dev = dev
        self.folder = Path(dev.options["folder"])
        (self.folder / "done").mkdir(parents=True, exist_ok=True)

    def pull(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for path in sorted(self.folder.glob("*.csv")):
            with path.open(newline="", encoding="utf-8-sig") as fh:
                for row in csv.reader(fh):
                    if len(row) < 2 or not row[0].strip() or row[0].strip().lower() == "user_ref":
                        continue
                    try:
                        at = datetime.strptime(row[1].strip(), FMT)
                    except ValueError:
                        continue
                    events.append(
                        _event(
                            self.dev.device_id,
                            row[0],
                            at,
                            row[2].strip().lower() if len(row) > 2 else "unknown",
                        )
                    )
            shutil.move(str(path), self.folder / "done" / path.name)
        return events


def build(dev: DeviceConfig, buffer: Buffer) -> Source:
    if dev.source == "zk_tcp":
        return ZkTcpSource(dev, buffer)
    if dev.source == "csv_folder":
        return CsvFolderSource(dev, buffer)
    raise SystemExit(f"Unknown source '{dev.source}' for device {dev.device_id}")

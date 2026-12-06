"""Durable local queue (SQLite). Punches are written here first and deleted only after the
server acknowledged them, so a network or server outage never loses data."""

import json
import sqlite3
from pathlib import Path
from typing import Any


class Buffer:
    def __init__(self, path: Path) -> None:
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY, event TEXT NOT NULL,"
            " identity TEXT UNIQUE NOT NULL)"
        )
        self._db.execute("CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT)")

    def add(self, events: list[dict[str, Any]]) -> int:
        added = 0
        for e in events:
            identity = f"{e['device_id']}|{e['device_user_ref']}|{e['punched_at']}|{e['direction']}"
            cur = self._db.execute(
                "INSERT OR IGNORE INTO outbox (event, identity) VALUES (?, ?)",
                (json.dumps(e), identity),
            )
            added += cur.rowcount
        return added

    def peek(self, limit: int = 500) -> list[tuple[int, dict[str, Any]]]:
        rows = self._db.execute("SELECT id, event FROM outbox ORDER BY id LIMIT ?", (limit,))
        return [(row[0], json.loads(row[1])) for row in rows]

    def ack(self, ids: list[int]) -> None:
        self._db.executemany("DELETE FROM outbox WHERE id = ?", [(i,) for i in ids])

    def size(self) -> int:
        return int(self._db.execute("SELECT count(*) FROM outbox").fetchone()[0])

    def get(self, key: str) -> str | None:
        row = self._db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set(self, key: str, value: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, value))

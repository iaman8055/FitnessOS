import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DeviceConfig:
    device_id: str
    source: str
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Config:
    server_url: str
    token: str
    data_dir: Path
    poll_seconds: int
    heartbeat_seconds: int
    devices: list[DeviceConfig]


def load(path: str | Path) -> Config:
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("server_url", "token"):
        if not raw.get(key):
            raise SystemExit(f"Config is missing '{key}'")
    if not str(raw["server_url"]).startswith("https://") and "localhost" not in raw["server_url"]:
        raise SystemExit(
            "server_url must use https:// (agent tokens must never travel in clear text)"
        )
    devices = [
        DeviceConfig(
            device_id=str(d["device_id"]),
            source=str(d["source"]),
            options={k: v for k, v in d.items() if k not in ("device_id", "source")},
        )
        for d in raw.get("devices", [])
    ]
    data_dir = Path(raw.get("data_dir", "./data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return Config(
        server_url=str(raw["server_url"]).rstrip("/"),
        token=str(raw["token"]),
        data_dir=data_dir,
        poll_seconds=max(10, int(raw.get("poll_seconds", 30))),
        heartbeat_seconds=max(30, int(raw.get("heartbeat_seconds", 60))),
        devices=devices,
    )

"""Agent loop: pull from every device → buffer locally → upload in batches → heartbeat.

Uploads are idempotent on the server, so retries after a timeout can't create duplicates.
"""

import argparse
import logging
import logging.handlers
import socket
import time
from typing import Any

import httpx

from fos_agent import __version__
from fos_agent.buffer import Buffer
from fos_agent.config import Config, load
from fos_agent.sources import Source, build

log = logging.getLogger("fos_agent")


def _setup_logging(cfg: Config) -> None:
    handler = logging.handlers.RotatingFileHandler(
        cfg.data_dir / "agent.log", maxBytes=5_000_000, backupCount=5
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[handler, logging.StreamHandler()],
    )


class Agent:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.buffer = Buffer(cfg.data_dir / "buffer.sqlite3")
        self.sources: dict[str, Source] = {d.device_id: build(d, self.buffer) for d in cfg.devices}
        self.status: dict[str, dict[str, Any]] = {}
        self.http = httpx.Client(
            base_url=f"{cfg.server_url}/api/v1/integrations/biometric",
            headers={
                "Authorization": f"Bearer {cfg.token}",
                "User-Agent": f"fos-agent/{__version__}",
            },
            timeout=30,
        )
        self.last_heartbeat = 0.0
        self.backoff = 0

    def pull_all(self) -> None:
        for device_id, source in self.sources.items():
            try:
                events = source.pull()
                added = self.buffer.add(events)
                self.status[device_id] = {"device_id": device_id, "reachable": True}
                if added:
                    log.info("device %s: %d new punch(es)", device_id, added)
            except Exception as exc:  # one bad device must not stop the others
                log.warning("device %s: %s", device_id, exc)
                self.status[device_id] = {
                    "device_id": device_id,
                    "reachable": False,
                    "error": str(exc)[:300],
                }

    def upload(self) -> None:
        while batch := self.buffer.peek(500):
            ids, events = [b[0] for b in batch], [b[1] for b in batch]
            r = self.http.post(
                "/agents/events", json={"agent_version": __version__, "events": events}
            )
            if r.status_code in (401, 403):
                raise PermissionError(f"Server refused the agent ({r.status_code}): {r.text[:200]}")
            r.raise_for_status()
            body = r.json()
            self.buffer.ack(ids)
            log.info(
                "uploaded %d (new %d, duplicates %d)",
                len(ids),
                body["accepted"],
                body["duplicates"],
            )
            for msg in body.get("rejected", []):
                log.warning("server rejected: %s", msg)

    def heartbeat(self) -> None:
        r = self.http.post(
            "/agents/heartbeat",
            json={
                "version": __version__,
                "hostname": socket.gethostname()[:80],
                "devices": list(self.status.values()),
            },
        )
        r.raise_for_status()
        latest = r.json().get("latest_agent_version")
        if latest and latest != __version__:
            log.warning("a newer agent version is available: %s (running %s)", latest, __version__)
        self.last_heartbeat = time.monotonic()

    def run_once(self) -> None:
        self.pull_all()
        try:
            self.upload()
            if time.monotonic() - self.last_heartbeat >= self.cfg.heartbeat_seconds:
                self.heartbeat()
            self.backoff = 0
        except PermissionError:
            raise
        except Exception as exc:
            self.backoff = min(self.backoff + 1, 6)
            log.warning("server unreachable (%s); %d punch(es) buffered", exc, self.buffer.size())

    def run(self) -> None:
        log.info("fos-agent %s starting with %d device(s)", __version__, len(self.sources))
        while True:
            self.run_once()
            time.sleep(self.cfg.poll_seconds * (2**self.backoff if self.backoff else 1))


def main() -> None:
    parser = argparse.ArgumentParser(description="FitnessOS local attendance agent")
    parser.add_argument("--config", default="agent.toml")
    parser.add_argument("--once", action="store_true", help="pull and upload once, then exit")
    args = parser.parse_args()
    cfg = load(args.config)
    _setup_logging(cfg)
    agent = Agent(cfg)
    if args.once:
        agent.run_once()
    else:
        agent.run()


if __name__ == "__main__":
    main()

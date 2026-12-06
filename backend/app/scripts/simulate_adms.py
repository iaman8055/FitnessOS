"""SIMULATOR — not a real device.

Speaks the ZKTeco/eSSL ADMS push protocol as described in the vendor's published PUSH SDK
documentation, so the ingestion path can be exercised without hardware. Passing this
simulator does NOT mean a real device model is compatible (docs/DEVICE_COMPATIBILITY.md).

Usage (register a device with connection "ADMS push" and this serial first):
    uv run python -m app.scripts.simulate_adms --url http://localhost:8080 --serial SIM0001 \
        --users 1001,1002,1003 --punches 5
"""

import argparse
import random
from datetime import datetime, timedelta

import httpx


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--url", default="http://localhost:8080")
    p.add_argument("--serial", required=True)
    p.add_argument("--users", default="1001,1002,1003", help="device user numbers (PINs)")
    p.add_argument("--punches", type=int, default=5)
    p.add_argument("--minutes-back", type=int, default=120, help="spread punches over this window")
    args = p.parse_args()
    base = f"{args.url.rstrip('/')}/iclock"
    params = {"SN": args.serial}
    with httpx.Client(timeout=10) as http:
        r = http.get(f"{base}/cdata", params={**params, "options": "all", "pushver": "2.4.1"})
        print("handshake:", r.status_code, r.text.splitlines()[:2])
        if r.status_code != 200:
            return
        now = datetime.now()
        users = [u.strip() for u in args.users.split(",") if u.strip()]
        lines = []
        for _ in range(args.punches):
            at = now - timedelta(minutes=random.randint(0, args.minutes_back))  # noqa: S311
            lines.append(f"{random.choice(users)}\t{at:%Y-%m-%d %H:%M:%S}\t0\t1\t0\t0\t0")  # noqa: S311
        r = http.post(
            f"{base}/cdata",
            params={**params, "table": "ATTLOG", "Stamp": "9999"},
            content="\n".join(lines).encode(),
            headers={"Content-Type": "text/plain"},
        )
        print("upload:", r.status_code, r.text)
        r = http.get(f"{base}/getrequest", params=params)
        print("commands:", r.status_code, r.text)


if __name__ == "__main__":
    main()

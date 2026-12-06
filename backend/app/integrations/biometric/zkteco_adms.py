"""ZKTeco / eSSL "ADMS" (PUSH SDK) cloud push protocol — the parts FitnessOS uses.

Status: implemented from the vendor's published PUSH protocol description; **not yet validated
against real hardware** (docs/DEVICE_COMPATIBILITY.md). Firmware variants differ in field
order and options; only ATTLOG uploads are consumed.

Flow: the device polls ``GET /iclock/cdata?SN=…&options=all`` (we answer with options),
uploads punches with ``POST /iclock/cdata?SN=…&table=ATTLOG`` (tab-separated lines), and polls
``GET /iclock/getrequest?SN=…`` for commands (we never send any).
"""

from datetime import datetime

from app.integrations.biometric.base import Direction, Punch

# Punch "status" codes: 0 check-in, 1 check-out, 2 break-out, 3 break-in, 4 OT-in, 5 OT-out.
_STATUS: dict[str, Direction] = {
    "0": "in",
    "1": "out",
    "2": "out",
    "3": "in",
    "4": "in",
    "5": "out",
}
# Verify modes commonly seen: 0 password, 1 fingerprint, 2 card, 15 face.
_VERIFY = {"0": "password", "1": "fingerprint", "2": "card", "15": "face", "4": "card"}
MAX_LINES = 2000


def handshake(serial: str, stamp: str = "None") -> str:
    """Options returned to ``GET /iclock/cdata``. Realtime upload, no operation logs/photos."""
    return "\n".join(
        [
            f"GET OPTION FROM: {serial}",
            f"ATTLOGStamp={stamp}",
            "OPERLOGStamp=9999",
            "ATTPHOTOStamp=None",
            "ErrorDelay=60",
            "Delay=30",
            "TransTimes=00:00;14:05",
            "TransInterval=1",
            "TransFlag=TransData AttLog",
            "TimeZone=0",
            "Realtime=1",
            "Encrypt=None",
        ]
    )


class AdmsParseError(ValueError):
    pass


def parse_attlog(body: str) -> tuple[list[Punch], int]:
    """Parse an ATTLOG upload. Returns (punches, rejected_line_count). Lines look like
    ``PIN\tYYYY-MM-DD HH:MM:SS\tstatus\tverify\tworkcode\t…``."""
    lines = [ln for ln in body.replace("\r\n", "\n").split("\n") if ln.strip()]
    if len(lines) > MAX_LINES:
        raise AdmsParseError(f"Too many lines in one upload ({len(lines)})")
    punches: list[Punch] = []
    rejected = 0
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 2:
            rejected += 1
            continue
        pin = parts[0].strip()
        try:
            at = datetime.strptime(parts[1].strip(), "%Y-%m-%d %H:%M:%S")
        except ValueError:
            rejected += 1
            continue
        if not pin or len(pin) > 40:
            rejected += 1
            continue
        status = parts[2].strip() if len(parts) > 2 else ""
        verify = parts[3].strip() if len(parts) > 3 else ""
        punches.append(
            Punch(
                device_user_ref=pin,
                punched_at=at,
                direction=_STATUS.get(status, "unknown"),
                verify_mode=_VERIFY.get(verify, verify or None),
                raw={"status": status, "verify": verify, "fields": len(parts)},
            )
        )
    return punches, rejected

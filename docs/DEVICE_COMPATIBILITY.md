# Biometric device compatibility

FitnessOS doesn't claim universal device support. This page says exactly what has been built and
what has been **validated with real hardware**. Fingerprint and face templates never leave the
device: FitnessOS only receives the device user number and the punch time (ADR-011).

Status as of 2026-12-06 (Phase 11):

| Connection | Devices | Built | Validated with hardware | Notes |
|---|---|---|---|---|
| **Front-desk check-in** | none needed | ✅ | n/a | Works on every plan. Use it while devices are down or for members who aren't enrolled. |
| **ADMS push** (`/iclock/*`) | ZKTeco and eSSL models with "Cloud server"/ADMS push firmware | ✅ (from the published PUSH protocol) | ❌ **Not yet** | Only `ATTLOG` uploads are read. No commands are ever sent to devices. Simulator: `backend/app/scripts/simulate_adms.py` (**simulator, not a device**). |
| **Local agent, `zk_tcp`** | ZKTeco/eSSL over TCP 4370 (via the open-source `pyzk`) | ✅ | ❌ **Not yet** | For devices without cloud push. Behaviour varies by firmware. |
| **Local agent, `csv_folder`** | Any device or vendor software that exports attendance logs to CSV | ✅ | Format-level only | Columns: `user_ref, YYYY-MM-DD HH:MM:SS, [in/out]`. Device-local time. |
| Third-party attendance vendor APIs | none | ❌ | ❌ | Added only for a validated vendor. |

## Known weaknesses (ADMS push)

- Most ADMS firmware talks plain HTTP and has **no authentication**. FitnessOS identifies the
  device by serial number, so a leaked serial could be used to send fake punches. Mitigations:
  set **Allowed IP addresses** on the device (the gym's public IP), keep the device disabled when
  not in use, watch the unknown-users queue, and prefer devices/firmware that support HTTPS.
  Requests are rate-limited per serial and at the edge.
- Device clocks drift. Punch times are taken from the device (in the device's or the gym's time
  zone). Keep device time synced (NTP where the firmware allows).
- Many devices record **entry only**. FitnessOS then shows check-ins, never "live occupancy".

## Validating a device model (to do before a gym relies on it)

1. Register the device (ADMS: serial number; agent: device id in `agent.toml`).
2. Enrol 3–5 test users on the device and link their user numbers in FitnessOS.
3. Punch each user several times, including inside the duplicate window, and (for in/out
   devices) on exit.
4. Take the device offline for 30+ minutes, punch, reconnect: every punch must arrive exactly once.
5. Check times against a reference clock, in the gym's time zone.
6. Record manufacturer, model, firmware, connection and the results in the table above.

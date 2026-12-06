# FitnessOS local agent

A small service that runs on a computer in the gym's network. It pulls punches from
biometric devices that can't push to the cloud, keeps them in a local SQLite queue while the
internet is down, and uploads them to FitnessOS. It never reads or stores fingerprint or face
templates: only the device user number and the punch time.

> **Compatibility:** see `docs/DEVICE_COMPATIBILITY.md`. The `zk_tcp` source has **not yet been
> validated with real hardware**. Test it with your device model before relying on it.

## Set up

1. In FitnessOS → Attendance → Devices, **add an agent** for the branch. Copy the token (it's
   shown once).
2. Add each device with connection **Local agent** and note its device id.
3. On the gym computer (Python 3.11+):
   ```
   pip install "fos-agent[zk]"      # or without [zk] if you only use csv_folder
   cp agent.example.toml agent.toml # fill in server_url, token and devices
   fos-agent --config agent.toml --once   # try one cycle
   ```
4. Run it as a service:
   - **Windows:** with [NSSM](https://nssm.cc): `nssm install FitnessOSAgent "C:\Python311\Scripts\fos-agent.exe" --config C:\fos-agent\agent.toml`.
   - **Linux (systemd):** `ExecStart=/usr/local/bin/fos-agent --config /etc/fos-agent/agent.toml`, `Restart=always`, run as a dedicated user.

## How it behaves

- Pulls every `poll_seconds`, uploads in batches of 500, heartbeats every `heartbeat_seconds`.
- Server outage: punches stay in `data/buffer.sqlite3`; retries back off up to ~30 minutes.
- Uploads are idempotent, so re-sending after a timeout never creates duplicate visits.
- Logs: `data/agent.log` (rotated). The FitnessOS device page shows the agent's last heartbeat,
  version and each device's reachability.
- A 401/403 from the server (token rotated or agent disabled) stops the agent. Update the token
  and restart it.

# Deploying FitnessOS to a VPS

One Ubuntu server runs the app in Docker. The database and file storage stay on Supabase, Redis on
Upstash and email on Gmail, so the server holds no data that needs backing up except its
`deploy/.env` file.

```
Phone / browser ──HTTPS──▶ Caddy (80/443, automatic certificates)
                              ├── /api, /iclock ──▶ api (FastAPI)  ──▶ Supabase Postgres + Storage
                              └── everything else ─▶ web (Next.js)      Upstash Redis
                           worker + beat (Celery) ──▶ AI, email, reminders, reports
eSSL device ──HTTP :80 /iclock──▶ Caddy ──▶ api
```

Files: `deploy/compose.prod.yml`, `deploy/.env.example`, `deploy/deploy.sh`, `infra/caddy/Caddyfile`.

## 1. What you need

- **A VPS:** Ubuntu 24.04, at least **2 vCPU and 2 GB RAM** (4 GB is more comfortable: building
  the frontend needs memory). Any provider works (Hetzner, DigitalOcean, Hostinger, AWS Lightsail…).
- **A domain** you control, e.g. `app.yourgym.com`. HTTPS, the installable app and secure login
  all need one.
- Your working values from `backend/.env` (database, Redis, SMTP, NVIDIA, YouTube keys).

## 2. Point the domain at the server

At your domain provider, add an **A record**: name `app` (or `@` for the bare domain) → the VPS's
public IPv4 address. Check it from your PC after a few minutes: `nslookup app.yourgym.com`.

## 3. Prepare the server (once)

SSH in as root (`ssh root@SERVER_IP`), then:

```bash
apt update && apt -y upgrade

# A normal user for running things (replace "deploy" if you like)
adduser deploy && usermod -aG sudo deploy

# Firewall: SSH, HTTP, HTTPS only
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw --force enable

# 2 GB of swap so the frontend build doesn't run out of memory
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

# Docker (official installer) and let "deploy" use it
curl -fsSL https://get.docker.com | sh
usermod -aG docker deploy

mkdir -p /opt/fitnessos && chown deploy:deploy /opt/fitnessos
```

Log out and back in as `deploy` (`ssh deploy@SERVER_IP`) so the docker group applies.

## 4. Get the code onto the server

The GitHub repository is private, so give the server read access with a deploy key:

```bash
ssh-keygen -t ed25519 -C "fitnessos-vps" -f ~/.ssh/id_ed25519 -N ""
cat ~/.ssh/id_ed25519.pub
```

Copy the printed line into GitHub → the repository → **Settings → Deploy keys → Add deploy key**
(read-only). Then:

```bash
git clone git@github.com:iaman8055/FitnessOS.git /opt/fitnessos
cd /opt/fitnessos
```

## 5. Configure

```bash
cp deploy/.env.example deploy/.env
chmod 600 deploy/.env
nano deploy/.env
```

Fill in every value. Copy most from your `backend/.env`; the ones that differ are marked **PROD**
in the file:

| Setting | Production value |
|---|---|
| `APP_DOMAIN` | `app.yourgym.com` |
| `PUBLIC_APP_URL` | `https://app.yourgym.com` (invite and reset links use it) |
| `WHATSAPP_PROVIDER` | `disabled` (the app refuses `fake` in production) |
| `S3_*` | Supabase → Project Settings → **Storage → S3 Connection** and **S3 Access Keys**. Needed for gym logos |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `3` / `2`: Supabase's pooler allows few connections |

If Supabase **Network Restrictions** are on (Database settings), add the VPS IP.

## 6. Start it

```bash
bash deploy/deploy.sh --no-pull
```

The first build takes 5–10 minutes. It then runs database migrations, starts the API, worker,
scheduler and frontend, and Caddy fetches the HTTPS certificate (needs the DNS from step 2 and
ports 80/443 open). Check:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env ps     # all "running"/"healthy"
curl -s https://app.yourgym.com/api/v1/health/ready                    # "status":"ok"
```

Open `https://app.yourgym.com` in a browser.

## 7. Create the platform admin

Your Supabase database already has the accounts you made locally. To add one on the server:

```bash
docker compose -f deploy/compose.prod.yml --env-file deploy/.env run --rm api \
  python -m app.scripts.create_platform_admin --email you@yourgym.com --name "Your Name"
```

It asks for the password (nothing is stored in shell history). Then sign in, register gyms, and
invite owners: invite emails now carry `https://app.yourgym.com` links that work on any phone.

## 8. Updating

On your PC: commit and `git push`. On the server:

```bash
cd /opt/fitnessos && bash deploy/deploy.sh
```

It pulls, rebuilds, migrates and restarts. Users see a short "update available" toast in the app.

## 9. Day-to-day commands

```bash
alias fos='docker compose -f /opt/fitnessos/deploy/compose.prod.yml --env-file /opt/fitnessos/deploy/.env'
fos ps                       # status
fos logs -f api worker       # live logs (Ctrl+C to stop)
fos logs --tail 200 caddy    # certificate / proxy problems
fos restart api worker beat  # after editing deploy/.env
fos down                     # stop everything (data is on Supabase, nothing is lost)
```

Put the `alias` line in `~/.bashrc` to keep it.

## 10. Biometric devices (eSSL / ZKTeco ADMS)

On the device: **Comm → Cloud Server Setting**: server address `app.yourgym.com`, port **80**,
HTTPS off (or port 443 with HTTPS on, if the model supports it). Register the device's serial in
FitnessOS → Attendance → Devices first. See `docs/DEVICE_COMPATIBILITY.md`.

## Troubleshooting

| Symptom | Check |
|---|---|
| Browser shows a certificate error | `fos logs caddy`. Usually DNS doesn't point at this server yet, or port 80/443 is blocked (provider firewall too, not only ufw). |
| `migrate` exits with an error | `fos logs migrate`. Usually a wrong `DATABASE_MIGRATION_URL` (use port 5432, URL-encode the password). |
| API restarts in a loop | `fos logs api`. A setting refused in production (e.g. `WHATSAPP_PROVIDER=fake`) is named in the error. |
| Build killed / "exit code 137" | Out of memory: make sure swap is on (`free -h`) or use a 4 GB server. |
| Login works, then logs out on refresh | `PUBLIC_APP_URL`/`APP_DOMAIN` mismatch, or the site is opened over `http://`. |
| Invite emails don't arrive | `fos logs worker api | grep -i smtp`; check the Gmail app password. |
| Logo upload fails | `S3_*` settings; the bucket named in `S3_BUCKET` must exist in Supabase Storage. |

## Security checklist

- `deploy/.env` is `chmod 600` and never committed.
- Only ports 22, 80 and 443 are open; the API, worker and frontend are not reachable directly.
- `REFRESH_COOKIE_SECURE=true`, `DOCS_ENABLED=false`.
- Use SSH keys and disable password login (`PasswordAuthentication no` in `/etc/ssh/sshd_config`).
- Enable unattended security updates: `sudo apt install unattended-upgrades`.
- Supabase backups: daily backups are included on paid plans; on the free plan, schedule a
  `pg_dump` elsewhere.

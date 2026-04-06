# Production Deployment Guide

This guide covers deploying Human Memory as a single Docker container with TLS, email, backups, and upgrades.

---

## Quick Start (Docker)

```bash
docker build -t human-memory .
docker run -d \
  --name human-memory \
  -p 8000:8000 \
  -v hm-data:/app/data \
  -e SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
  -e ADMIN_API_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
  -e BASE_URL="https://your-domain.com" \
  human-memory
```

This works, but you'll want TLS termination and email for production. Read on.

---

## Docker Compose with TLS (Caddy)

Create `docker-compose.yml`:

```yaml
services:
  human-memory:
    build: .
    restart: unless-stopped
    volumes:
      - hm-data:/app/data
    env_file: .env
    expose:
      - "8000"

  caddy:
    image: caddy:2
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - caddy-data:/data
      - ./Caddyfile:/etc/caddy/Caddyfile

volumes:
  hm-data:
  caddy-data:
```

Create `Caddyfile`:

```
your-domain.com {
    reverse_proxy human-memory:8000
}
```

Caddy handles automatic HTTPS certificate provisioning via Let's Encrypt. Replace `your-domain.com` with your actual domain. Point your DNS A record at the server's IP before starting.

```bash
cp .env.example .env
# Edit .env with production values (see Required Environment Variables below)
docker compose up -d
```

---

## Required Environment Variables

These must be set for production. Do not use the defaults.

| Variable | How to generate | What happens if you don't |
|----------|----------------|--------------------------|
| `SECRET_KEY` | `python3 -c "import secrets; print(secrets.token_hex(32))"` | Session cookies are signed with a known key — anyone can forge sessions |
| `ADMIN_API_KEY` | `python3 -c "import secrets; print(secrets.token_hex(32))"` | Admin endpoints (backup, freeze) are inaccessible (returns 401) |
| `BASE_URL` | Your public URL, e.g. `https://hm.example.com` | Magic links and bootstrap prompts point to `localhost:8000` |

### Email (Resend HTTP API)

Magic link login requires a working email provider. Without it, users can't create accounts or log in.

| Variable | Example | Required |
|----------|---------|----------|
| `SMTP_PASSWORD` | `re_xxxxxxxxxxxx` | Yes — Resend API key |
| `SMTP_FROM_EMAIL` | `noreply@yourdomain.com` | Yes |

The service uses the [Resend HTTP API](https://resend.com/) for email delivery (`POST https://api.resend.com/emails`). Despite the `SMTP_PASSWORD` variable name (legacy), this is a Resend API key, not an SMTP credential. No SMTP host/port/TLS config is needed.

If `SMTP_PASSWORD` is empty and `BASE_URL` starts with `https`, magic link login returns 503 (fail-closed).

---

## Data Directory

All persistent state lives under `/app/data` inside the container:

```
/app/data/
├── human_memory.db          # SQLite database (WAL mode)
├── human_memory.db-wal      # WAL file (flushed every 5 min + on shutdown)
├── human_memory.db-shm      # Shared memory file (transient)
├── keys/
│   ├── private.pem           # RS256 private key (auto-generated on first run)
│   └── public.pem            # RS256 public key
└── backups/                  # Backup directory (created on first backup)
    └── human_memory_20260324T120000Z.db
```

**Mount this as a named volume or host path.** If the volume is lost, all user data, keys, and tokens are gone.

### RS256 Keys

Generated automatically on first startup if not present. These keys sign all JWTs (PATs and session tokens).

**If you lose the private key:** All existing PATs and sessions become invalid. Users must log in again and create new tokens. No data is lost — just auth state.

**To persist across container rebuilds:** The Docker volume handles this. If you're using a host mount, back up `data/keys/` alongside the database.

---

## Backups

### Manual Backup via Admin API

```bash
curl -X POST https://your-domain.com/admin/backup \
  -H "X-Admin-Key: your-admin-api-key"
```

This checkpoints the WAL (flushes all pending writes to the main DB file) and copies the database to the backup directory. Response:

```json
{"path": "data/backups/human_memory_20260324T120000Z.db", "size_bytes": 98304, "timestamp": "20260324T120000Z"}
```

### Automated Backup (cron)

Add to the host's crontab (runs hourly):

```bash
0 * * * * curl -sf -X POST http://localhost:8000/admin/backup -H "X-Admin-Key: your-admin-api-key" >> /var/log/hm-backup.log 2>&1
```

If running inside Docker Compose, use the container's internal hostname:

```bash
0 * * * * docker exec human-memory-human-memory-1 curl -sf -X POST http://localhost:8000/admin/backup -H "X-Admin-Key: your-admin-api-key" >> /var/log/hm-backup.log 2>&1
```

### Offsite Backup

The backup files are plain SQLite databases. Copy them offsite with any tool:

```bash
# Example: sync backups to S3-compatible storage
aws s3 sync /path/to/hm-data/backups/ s3://your-bucket/hm-backups/
```

### WAL Checkpointing

The service automatically checkpoints the WAL every 5 minutes (configurable via `WAL_CHECKPOINT_INTERVAL_SECONDS`). This flushes pending writes to the main database file so that file-level copies are consistent. A final TRUNCATE checkpoint runs on graceful shutdown.

**What this means for backups:** If you copy the `.db` file directly (without using the admin backup endpoint), also copy the `.db-wal` file. Or just use the admin endpoint — it checkpoints first, so the copy is always self-contained.

---

## Upgrading

1. Pull the new image (or rebuild):
   ```bash
   docker compose build
   ```

2. Restart the container:
   ```bash
   docker compose up -d
   ```

Schema migrations run automatically on startup. The `schema_version` table tracks which migrations have been applied. If a migration fails, it rolls back and the service refuses to start — your data is safe.

**Before upgrading:** Take a backup via the admin endpoint. This is your rollback path if something goes wrong.

**Rollback procedure:**
1. Stop the container
2. Replace the database file with the backup
3. Start the container with the previous image

---

## Health Check

```bash
curl https://your-domain.com/health
```

```json
{
  "status": "ok",
  "version": "1.0.0",
  "schema_version": 7,
  "uptime_seconds": 3600.1,
  "db_size_bytes": 98304,
  "wal_size_bytes": 0,
  "last_checkpoint": "2026-03-24T12:00:00Z",
  "email_configured": true
}
```

Use this for Docker health checks or external monitoring:

```yaml
# In docker-compose.yml, under the human-memory service:
healthcheck:
  test: ["CMD", "curl", "-sf", "http://localhost:8000/health"]
  interval: 30s
  timeout: 5s
  retries: 3
```

---

## Monitoring

The service logs structured JSON to stdout (configurable via `LOG_FORMAT`). Every request is logged with method, path, status code, and latency. Key things to watch:

- **`status: 429`** — Rate limiting is firing. An agent may be too aggressive.
- **`status: 503`** — A namespace is frozen, or the DB is unavailable.
- **`wal_checkpoint` log entries** — Confirm the background checkpoint is running.
- **`db_size_bytes` in `/health`** — Track storage growth over time.

For alerting, pipe container logs to your preferred log aggregator (Datadog, Grafana Loki, CloudWatch, etc.) and alert on error rates or missing checkpoint logs.

---

## Security Checklist

- [ ] `SECRET_KEY` is a random 32+ byte hex string (not the default)
- [ ] `ADMIN_API_KEY` is set and kept secret
- [ ] HTTPS is enabled (via Caddy, nginx, or cloud load balancer)
- [ ] SMTP credentials are not committed to version control
- [ ] The `.env` file is in `.gitignore` (it is by default)
- [ ] The data volume is not publicly accessible
- [ ] Backups are stored offsite (not just on the same disk)

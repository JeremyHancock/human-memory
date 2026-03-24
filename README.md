# Human Memory

Human-owned persistent state for AI agents. Durable, structured, cross-session memory under explicit human control.

**Status:** Phase 1.5 complete — standalone service with PAT auth, FTS5 search, MCP tool server, admin/backup endpoints, schema versioning, and production deployment guide.

---

## Quickstart

### Local Development

```bash
# Clone and install
git clone <repo-url> && cd human-memory
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Run (RS256 keys and database auto-created on first start)
uvicorn human_memory.main:app --reload
```

The service starts at `http://localhost:8000`. No SMTP is needed for development — magic link tokens are returned directly in the login response (`_dev_link`).

### Docker

```bash
docker build -t human-memory .
docker run -p 8000:8000 -v hm-data:/app/data human-memory
```

### First Steps

1. **Sign up:** `POST /auth/login` with `{"email": "you@example.com"}`
2. **Verify:** Follow the magic link (or use `_dev_link` in dev mode)
3. **Create a PAT:** Go to `/dashboard/tokens` or `POST /api/tokens`
4. **Store memory:** `POST /memory/store` with your PAT as a Bearer token
5. **Bootstrap an agent:** Give it the output of `GET /bootstrap` plus the PAT

---

## API

All memory endpoints require `Authorization: Bearer <PAT>`. Tokens are scoped to `memory:store`, `memory:retrieve`, `memory:list`, and/or `memory:search`.

### Memory

| Endpoint | Scope | Description |
|----------|-------|-------------|
| `POST /memory/store` | `memory:store` | Create or update a JSON document at a key |
| `POST /memory/retrieve` | `memory:retrieve` | Retrieve a document by exact key (always 200, `found: true/false`) |
| `POST /memory/list` | `memory:list` | List keys by prefix with cursor pagination (metadata only, never values) |
| `POST /memory/search` | `memory:search` | Full-text search across memories (returns snippets, never full values) |
| `POST /memory/briefing` | `memory:list` | Namespace summary — counts, quota, top prefixes, recent keys |

### Auth & Tokens

| Endpoint | Auth | Description |
|----------|------|-------------|
| `POST /auth/login` | None | Request a magic link for email |
| `GET /auth/verify` | None | Verify magic link, set session cookie |
| `POST /api/tokens` | Session | Create a PAT (displayed once, never stored) |
| `GET /api/tokens` | Session | List active PATs |
| `POST /api/tokens/{jti}/revoke` | Session | Revoke a PAT |

### Admin

| Endpoint | Auth | Description |
|----------|------|-------------|
| `POST /admin/backup` | `X-Admin-Key` | Create an atomic database backup |
| `GET /admin/namespace/{id}/status` | `X-Admin-Key` | Get namespace status (writable, quota, counts) |
| `POST /admin/namespace/{id}/set-writable` | `X-Admin-Key` | Freeze or thaw a namespace |

### MCP

| Endpoint | Description |
|----------|-------------|
| `POST /mcp` | JSON-RPC 2.0 MCP tool server (store, retrieve, list, search, briefing) |
| `GET /.well-known/mcp.json` | MCP discovery metadata |

### Other

| Endpoint | Description |
|----------|-------------|
| `GET /health` | Health check with operational metrics (uptime, DB size, counters) |
| `GET /bootstrap` | Agent bootstrap prompt with API instructions |

---

## Architecture

```
FastAPI (ASGI)
├── Auth middleware ─── RS256 JWT validation, scope enforcement
├── Rate limiter ────── Per-namespace sliding window
├── Memory router ──── store / retrieve / list
├── Auth router ────── Magic link login, PAT CRUD
├── Dashboard router ── Server-rendered Jinja2 (overview, browse, tokens, audit)
└── SQLite WAL ──────── Namespace-isolated storage, audit log
```

### Key Design Decisions

- **Namespace isolation at the storage layer.** Every query includes `namespace_id` in the WHERE clause.
- **Canonical JSON is source of truth.** `size_bytes` and revisions computed from `json.dumps(sort_keys=True)`.
- **Audit log never contains values.** Only operation metadata.
- **PATs displayed once.** Not stored in plaintext after creation.
- **Delete is human-only.** Dashboard only, not in the agent API.

### Quotas & Limits

| Limit | Default |
|-------|---------|
| Namespace storage | 100 MB |
| Document count | 10,000 |
| Document size | 256 KB |
| Metadata size | 2 KB |
| Store rate | 60/min per namespace |
| Retrieve/List rate | 120/min per namespace |

---

## Project Structure

```
human-memory/
├── src/human_memory/
│   ├── main.py                 # FastAPI app, lifespan, middleware
│   ├── config.py               # pydantic-settings, env vars
│   ├── database.py             # SQLite WAL setup, schema
│   ├── models/                 # Pydantic request/response models
│   ├── routers/                # memory, auth, dashboard
│   ├── services/               # memory, token, account, namespace, audit, email
│   ├── middleware/              # auth (Bearer JWT), rate limiter
│   └── utils/                  # json_canon, crypto
├── templates/                  # Jinja2 dashboard templates
├── static/                     # CSS
├── tests/
│   ├── conftest.py             # Shared fixtures (isolated DB, keys, test client)
│   ├── unit/                   # Service and utility tests
│   └── integration/            # Full HTTP stack tests
├── docs/
│   ├── design/                 # Core design docs (v2 is the spec)
│   ├── reviews/                # Multi-AI adversarial reviews (rounds 7–9)
│   ├── implementation-plan.md  # Phase 1 build plan
│   └── phase-1.5-plan.md      # Next phase plan
├── pyproject.toml
├── Dockerfile
└── .env.example
```

---

## Testing

```bash
# All tests
pytest

# Unit tests only
pytest tests/unit/

# Integration tests only
pytest tests/integration/

# Verbose with short tracebacks
pytest -v --tb=short
```

**225 tests** covering JSON canonicalization, token lifecycle, memory operations, account management, rate limiting, email service, namespace isolation, quota enforcement, auth flows, admin endpoints, schema versioning, and the full HTTP API.

---

## Configuration

All settings are configured via environment variables. See `.env.example` for the full list.

Key variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRET_KEY` | `change-me-in-production` | Session cookie signing key |
| `ADMIN_API_KEY` | — | Admin endpoint auth (backup, freeze). Required in production. |
| `DATABASE_PATH` | `data/human_memory.db` | SQLite database location |
| `BASE_URL` | `http://localhost:8000` | Public URL (used in magic links, bootstrap) |
| `SMTP_HOST` / `SMTP_USERNAME` / `SMTP_PASSWORD` | — | SMTP for magic links (optional in dev) |
| `BACKUP_PATH` | `data/backups` | Directory for database backups |
| `LOG_LEVEL` | `info` | Logging level |
| `LOG_FORMAT` | `json` | `json` or `console` |

RS256 keys are auto-generated on first run if not present at the configured paths.

For production deployment (Docker Compose, TLS, backups, upgrades), see **[docs/deployment.md](docs/deployment.md)**.

---

## Tech Stack

| Component | Choice |
|-----------|--------|
| Language | Python 3.12 |
| Framework | FastAPI |
| Database | SQLite (WAL mode) |
| Auth | RS256 JWTs (PyJWT + cryptography) |
| Sessions | Magic link + signed cookies (itsdangerous) |
| Dashboard | Jinja2 server-rendered |
| Logging | structlog (JSON to stdout) |
| Deployment | Docker (single container) |

---

## Design Documents

The design went through multiple rounds of multi-AI adversarial review before implementation.

### `docs/design/` — Core Design

| File | Description | Status |
|------|-------------|--------|
| `strategic-direction.md` | Build order, resolved open questions, anchor store strategy | **Start here** |
| `human-memory-service-design-v2.md` | Foundational design doc — §6 (API), §8 (Storage), §9 (Keys) are the implementation spec | **Build from this** |

### `docs/reviews/round9/` — Passport Presentation Contract

| File | Description |
|------|-------------|
| `round9-d1-revision.md` | Jeremy's revised D1 proposal (passport presentation framing) |
| `round9-d1-synthesis.md` | **Final synthesis — all 6 questions resolved unanimously** |
| `grok-round9-d1.md` / `chatgpt-round9-d1.md` / `cascade-round9-d1.md` | Individual reviews |

### `docs/reviews/round8/` — Decision-Forcing Round 8

| File | Description |
|------|-------------|
| `round8-decision-prompt.md` | Decision-forcing prompt (6 Tier-1 decisions) |
| `round8-synthesis.md` | **Final synthesis — all 6 decisions accepted unanimously** |
| `grok-round8-decisions.md` / `chatgpt-round8-decisions.md` / `cascade-round8-decisions.md` | Individual positions |

### `docs/reviews/round7/` — Adversarial Review

| File | Description |
|------|-------------|
| `adversarial-review-brief.md` | Review brief sent to all AIs |
| Individual reviews | Grok, ChatGPT, Cascade, Claude |

### `docs/early-proposals/` — Pre-Adversarial Designs

| File | Description |
|------|-------------|
| `chatgpt-agent-memory-design.md` / `claude-agent-memory-design.md` / `grok-agent-memory-design.md` | Original design inputs |

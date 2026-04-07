# Human Memory

**Memory for AI. Owned by humans.**

Human Memory is a standalone API service that gives AI agents persistent, structured, cross-session storage — owned and controlled by the human, not the agent. Agents store and retrieve JSON documents; humans see everything, control access via scoped tokens, and can delete anything.

**Live at:** [memory.agentcafe.io](https://memory.agentcafe.io)

---

## Quickstart

### Local Development

```bash
git clone https://github.com/JeremyHancock/human-memory.git && cd human-memory
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

uvicorn human_memory.main:app --reload
```

The service starts at `http://localhost:8000`. No email setup needed for development — magic link tokens are returned directly in the login response (`_dev_link`).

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
├── Memory router ──── store / retrieve / list / search / briefing
├── Auth router ────── Magic link login, PAT CRUD
├── Dashboard router ── Server-rendered Jinja2 (overview, browse, tokens, audit)
├── MCP server ──────── JSON-RPC 2.0, 5 tools
├── Admin router ────── Backup, freeze/thaw, namespace status
└── SQLite WAL ──────── Namespace-isolated storage, audit log, FTS5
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
│   ├── database.py             # SQLite WAL setup, schema, migrations
│   ├── mcp_server.py           # MCP JSON-RPC 2.0 tool server
│   ├── models/                 # Pydantic request/response models
│   ├── routers/                # memory, auth, dashboard, admin
│   ├── services/               # memory, token, account, namespace, audit, email
│   ├── middleware/              # auth (Bearer JWT), rate limiter
│   └── utils/                  # json_canon, crypto
├── templates/                  # Jinja2 templates (landing, dashboard, auth)
├── static/                     # CSS
├── scripts/                    # live-test.sh (end-to-end API test)
├── tests/
│   ├── conftest.py             # Shared fixtures (isolated DB, keys, test client)
│   ├── unit/                   # Service and utility tests
│   └── integration/            # Full HTTP stack tests
├── docs/
│   ├── design/                 # Core design docs (v2 is the spec)
│   ├── reviews/                # Multi-AI adversarial reviews (rounds 7–9)
│   └── deployment.md           # Production deployment guide
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
└── .env.example
```

---

## Testing

```bash
pytest                   # all 234 tests
pytest tests/unit/       # unit tests only
pytest tests/integration/ # integration tests only
```

**234 tests** covering JSON canonicalization, token lifecycle, memory operations, account management, rate limiting, email service, namespace isolation, quota enforcement, auth flows, admin endpoints, schema versioning, MCP protocol, and the full HTTP API.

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
| `SMTP_PASSWORD` | — | Resend API key for magic link emails (optional in dev) |
| `SMTP_FROM_EMAIL` | `noreply@humanmemory.dev` | From address for magic link emails |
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
| Database | SQLite (WAL mode, FTS5) |
| Auth | RS256 JWTs (PyJWT + cryptography) |
| Sessions | Magic link + signed cookies (itsdangerous) |
| Email | Resend HTTP API |
| Dashboard | Jinja2 server-rendered |
| MCP | JSON-RPC 2.0 manual dispatch |
| Logging | structlog (JSON to stdout) |
| Deployment | Docker Compose + Caddy (TLS) |

---

## Status

- **Phase 1:** Complete — standalone PAT auth
- **Phase 1.5:** Complete — search, briefing, MCP, admin/backup, schema versioning, deployment, observability
- **Phase 2:** Complete — AgentCafe broker integration (dual auth, integration endpoints, brokered accounts)
- **Production:** v1.0.0 — live at https://memory.agentcafe.io, published on AgentCafe Menu (474 tests)

---

## Design Documents

The design went through multiple rounds of multi-AI adversarial review before implementation.

### `docs/design/` — Core Design

| File | Description | Status |
|------|-------------|--------|
| `strategic-direction.md` | Build order, resolved open questions, anchor store strategy | **Start here** |
| `human-memory-service-design-v2.md` | Foundational design doc — sections 6 (API), 8 (Storage), 9 (Keys) are the spec | **Build from this** |

### `docs/reviews/round9/` — Passport Presentation Contract

| File | Description |
|------|-------------|
| `round9-d1-revision.md` | Revised D1 proposal (passport presentation framing) |
| `round9-d1-synthesis.md` | Final synthesis — all 6 questions resolved unanimously |

### `docs/reviews/round8/` — Decision-Forcing Round 8

| File | Description |
|------|-------------|
| `round8-decision-prompt.md` | Decision-forcing prompt (6 Tier-1 decisions) |
| `round8-synthesis.md` | Final synthesis — all 6 decisions accepted unanimously |

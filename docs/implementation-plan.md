# Human Memory — Phase 1 Implementation Plan

**Date:** March 14, 2026
**Scope:** Standalone service, PAT-only. No broker integration.
**Source of truth:** `strategic-direction.md` + `human-memory-service-design-v2.md` (§6, §8, §9) + Round 8/9 syntheses

---

## Guiding Principles

1. **Phase 1 is PAT-only.** No AgentCafe, no broker tokens, no proxy integration.
2. **Every human's data is isolated by namespace.** Enforced at the storage layer, not just auth.
3. **Ship the dashboard day-1.** The "human-owned" claim requires a shipped dashboard.
4. **Do not write v3 of the design doc.** v2 + Round 8 + Round 9 ARE the design. Build from them.

---

## Tech Stack

| Component | Choice | Notes |
|-----------|--------|-------|
| Language | Python 3.12 | |
| Framework | FastAPI | ASGI, async-capable |
| Database | SQLite WAL mode | Own database file |
| Dashboard | Jinja2 server-rendered | Same FastAPI backend |
| Auth (PATs) | PyJWT + `cryptography` (RS256) | Self-issued JWTs |
| Session auth | Magic link → session cookie | `itsdangerous` for signed cookies |
| Email | SMTP (configurable) | Magic link delivery |
| Deployment | Docker (single container) | VPS or Cloud Run |
| Logging | `structlog` → stdout | JSON structured logs |

---

## Project Structure

```
human-memory/
├── src/
│   └── human_memory/
│       ├── __init__.py
│       ├── main.py                  # FastAPI app, lifespan, middleware
│       ├── config.py                # Settings via pydantic-settings / env vars
│       ├── database.py              # SQLite connection, migrations, WAL setup
│       ├── models/
│       │   ├── __init__.py
│       │   ├── memory.py            # Pydantic models for store/retrieve/list
│       │   ├── auth.py              # Token claims, account models
│       │   └── errors.py            # Error response models
│       ├── routers/
│       │   ├── __init__.py
│       │   ├── memory.py            # POST /memory/store, /retrieve, /list
│       │   ├── auth.py              # Magic link, session, PAT CRUD
│       │   └── dashboard.py         # Server-rendered dashboard routes
│       ├── services/
│       │   ├── __init__.py
│       │   ├── memory_service.py    # Core store/retrieve/list logic
│       │   ├── account_service.py   # Account creation, magic links
│       │   ├── token_service.py     # PAT creation, validation, revocation
│       │   ├── audit_service.py     # Audit log writes and reads
│       │   └── namespace_service.py # Namespace status, quota checks
│       ├── middleware/
│       │   ├── __init__.py
│       │   ├── auth_middleware.py   # Bearer token validation
│       │   └── rate_limiter.py      # Per-namespace rate limiting
│       └── utils/
│           ├── __init__.py
│           ├── json_canon.py        # JSON canonicalization
│           └── crypto.py            # Key generation, HMAC, JWT helpers
├── templates/                       # Jinja2 templates
│   ├── base.html
│   ├── dashboard/
│   │   ├── overview.html
│   │   ├── browse.html
│   │   ├── document.html
│   │   ├── tokens.html
│   │   ├── token_create.html
│   │   ├── audit.html
│   │   └── delete_confirm.html
│   └── auth/
│       ├── login.html
│       ├── magic_link_sent.html
│       └── signup.html
├── static/                          # CSS, minimal JS
│   └── style.css
├── tests/
│   ├── conftest.py
│   ├── test_memory_api.py
│   ├── test_auth.py
│   ├── test_token_service.py
│   ├── test_quota.py
│   ├── test_rate_limiter.py
│   ├── test_json_canon.py
│   └── test_dashboard.py
├── alembic/                         # Optional: if we want migration tooling
├── pyproject.toml
├── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Implementation Steps (Build Order)

### Step 1: Project Skeleton & Database

**Goal:** Runnable FastAPI app with SQLite database initialized.

- [ ] `pyproject.toml` with dependencies: `fastapi`, `uvicorn`, `pyjwt`, `cryptography`, `aiosqlite`, `jinja2`, `python-multipart`, `itsdangerous`, `structlog`, `pydantic-settings`, `httpx` (for tests)
- [ ] `config.py` — environment-based settings: `DATABASE_PATH`, `SECRET_KEY`, `JWT_PRIVATE_KEY_PATH`, `JWT_PUBLIC_KEY_PATH`, `BASE_URL`, `SMTP_*`, quota limits, rate limits
- [ ] `database.py` — SQLite setup with WAL mode, schema creation on startup
- [ ] Schema from v2 §8.2:
  - `memory_entries` (id, namespace_id, key, value_json, metadata_json, revision, size_bytes, created_at, updated_at) + indexes
  - `namespace_status` (namespace_id, writable, migration_state, updated_at)
  - `audit_log` (id, timestamp, issuer_id, operation, namespace_id, key, size_bytes, result, token_jti) + indexes
  - `revoked_tokens` (jti, revoked_at, expires_at)
  - **New for accounts:** `accounts` (id TEXT `hm_` prefixed UUID, email, namespace_id, created_at)
  - **New for PATs:** `personal_access_tokens` (jti, account_id, name, scopes_json, created_at, expires_at, last_used_at) — no plaintext token stored
- [ ] `main.py` — FastAPI app with lifespan handler (DB init), health check endpoint

**Validation:** App starts, `/health` returns 200, SQLite file created with all tables.

---

### Step 2: JSON Canonicalization & Key Validation Utilities

**Goal:** Pure functions, fully tested, no dependencies on the rest of the app.

- [ ] `json_canon.py`:
  - `canonicalize(value: Any) -> str` — `json.dumps(value, separators=(',',':'), sort_keys=True, ensure_ascii=False, allow_nan=False)`
  - Rejects `NaN`, `±Infinity`
  - Returns canonical bytes for `size_bytes` calculation
- [ ] Key validation: regex `^[a-z0-9][a-z0-9/_-]{2,127}$`, no consecutive slashes
- [ ] Pydantic models for API request/response bodies (v2 §6)
- [ ] Error response models matching v2 §6.7

**Validation:** Unit tests for canonicalization edge cases, key validation accept/reject lists from v2 §6.5.

---

### Step 3: Crypto & Token Service

**Goal:** RS256 key pair generation, JWT creation and validation for PATs.

- [ ] `crypto.py`:
  - Generate RS256 key pair on first run if not present (store in configured paths)
  - Load keys from PEM files
- [ ] `token_service.py`:
  - `create_pat(account_id, namespace_id, scopes, expires_in_days, name) -> (jwt_string, jti)`
  - PAT JWT claims per v2 Appendix B: `iss: "human-memory"`, `sub: <namespace_id>`, `scopes`, `exp`, `iat`, `jti`
  - `validate_token(token_string) -> TokenClaims` — verify signature, expiry, issuer, check revocation table
  - `revoke_token(jti, expires_at)` — add to `revoked_tokens`
  - `prune_expired_revocations()` — delete entries past `expires_at`
- [ ] Scopes: `memory:store`, `memory:retrieve`, `memory:list` (any combination)
- [ ] Max TTL: 365 days

**Validation:** Unit tests for JWT round-trip, expiry rejection, revocation rejection, scope validation.

---

### Step 4: Auth Middleware

**Goal:** Every memory API request validated via Bearer token.

- [ ] `auth_middleware.py`:
  - Extract `Authorization: Bearer <token>` header
  - Call `token_service.validate_token()`
  - Inject `namespace_id` and `scopes` into request state
  - Return 401 for missing/invalid/expired/revoked tokens
  - Return 403 for insufficient scopes
- [ ] Dependency injection pattern for FastAPI routes: `get_current_token_claims()`

**Validation:** Integration tests — valid token passes, expired/revoked/wrong-scope tokens rejected.

---

### Step 5: Core Memory API

**Goal:** The three endpoints from v2 §6, fully working with auth.

- [ ] `POST /memory/store` (v2 §6.1):
  - Validate key format (422 `invalid_key`)
  - Parse and canonicalize JSON value (422 `invalid_json`)
  - Validate metadata if present (413 `metadata_too_large`, primitive values only, max 2 KB)
  - Check namespace writable (503 `namespace_frozen`)
  - Check document size ≤ 256 KB (413 `document_too_large`)
  - Check namespace quota: total bytes ≤ 100 MB (413 `quota_exceeded`)
  - Check document count ≤ 10,000 (413 `document_count_exceeded`)
  - If `if_revision` provided: check match (409 `revision_mismatch` with `expected` and `actual`)
  - Upsert: create with revision 1, or increment revision
  - Return `{ status: "stored", key, revision, size_bytes }`
  - Log to audit

- [ ] `POST /memory/retrieve` (v2 §6.2):
  - Validate key format
  - Lookup by (namespace_id, key)
  - Found → return `{ found: true, key, revision, value, size_bytes, updated_at, metadata }`
  - Not found → return `{ found: false, key }` (200, never 404)
  - Log to audit

- [ ] `POST /memory/list` (v2 §6.3):
  - Optional `prefix` filter
  - `limit` (default 50, max 200)
  - Cursor-based pagination (opaque base64-encoded key)
  - Sort by key name ascending (OQ-11 resolved)
  - Return `{ keys: [{key, revision, size_bytes, updated_at, metadata}], next_cursor, total_count }`
  - **Never return document values**
  - Log to audit

**Validation:** Integration tests covering all success and error paths, quota enforcement, revision semantics.

---

### Step 6: Audit Logging

**Goal:** Every operation logged with metadata, never values.

- [ ] `audit_service.py`:
  - `log_operation(issuer_id, operation, namespace_id, key, size_bytes, result, token_jti)`
  - Write to `audit_log` table
  - `get_audit_log(namespace_id, limit, cursor)` — for dashboard
- [ ] Issuer ID for PATs: `"human-memory"`
- [ ] Immutable — no update or delete operations on audit entries

**Validation:** After each API call, audit entry exists with correct fields. Value never stored.

---

### Step 7: Rate Limiting

**Goal:** Per-namespace rate limits enforced in middleware.

- [ ] `rate_limiter.py`:
  - In-memory sliding window per namespace_id
  - Defaults: 60 stores/min, 120 retrieves/min, 120 lists/min
  - Returns 429 with `Retry-After` header on breach
  - Configurable via settings
- [ ] Applied after auth (need namespace_id from token)

**Validation:** Test that exceeding limits returns 429 with correct header.

---

### Step 8: Account System

**Goal:** Email + magic link signup/login, session cookies for dashboard.

- [ ] `accounts` table (from Step 1 schema)
- [ ] `account_service.py`:
  - `create_account(email) -> Account` — generates `hm_` prefixed UUIDv4, derives `namespace_id`
  - Namespace ID derivation: For Phase 1 with PAT-only, `namespace_id` = account UUID (per Round 9: HM internal UUID is the identity anchor). Prefix: `ns_`
  - `send_magic_link(email)` — generates signed token (itsdangerous, 15-min expiry), sends email with link
  - `verify_magic_link(token) -> Account` — validates token, returns or creates account
  - `get_account_by_email(email) -> Account | None`
- [ ] `routers/auth.py`:
  - `GET /auth/login` — render login form
  - `POST /auth/login` — accept email, send magic link, render "check your email" page
  - `GET /auth/verify?token=...` — verify magic link, set session cookie, redirect to dashboard
  - `GET /auth/signup` — render signup form (same flow as login for magic link)
  - `POST /auth/logout` — clear session cookie
- [ ] Session management: signed cookie (`itsdangerous`), configurable expiry (default 7 days)
- [ ] Email normalization: `email.lower().strip()` (Round 8 D6)

**Validation:** Full signup → magic link → verify → session → dashboard access flow works. Duplicate email prevented.

---

### Step 9: PAT Management (Dashboard)

**Goal:** Humans can create, view, and revoke PATs from the dashboard.

- [ ] `routers/dashboard.py` (PAT section):
  - `GET /dashboard/tokens` — list active PATs (name, scopes, created, expires, last_used)
  - `GET /dashboard/tokens/create` — render creation form (name, scopes checkboxes, expiry selector)
  - `POST /dashboard/tokens/create` — create PAT, display token **once**, store only metadata + jti hash
  - `POST /dashboard/tokens/{jti}/revoke` — add to revoked_tokens, remove from active list
- [ ] PAT displayed once at creation (not stored in plaintext after)
- [ ] Scopes: checkboxes for `memory:store`, `memory:retrieve`, `memory:list`
- [ ] Expiry options: 30 days, 90 days, 180 days, 365 days, custom

**Validation:** Create PAT → use it in API call → revoke → API call rejected.

---

### Step 10: Dashboard — Memory Browser

**Goal:** Full dashboard per v2 §11.

- [ ] `GET /dashboard` — namespace overview:
  - Usage stats (bytes used / 100 MB, documents / 10,000)
  - Active PATs count
  - Recent activity summary
  - Top prefixes
- [ ] `GET /dashboard/browse?prefix=&cursor=` — browse keys by prefix:
  - Paginated list (key, revision, size, updated_at, metadata summary)
  - Prefix filter input
  - Click-through to document view
- [ ] `GET /dashboard/document/{key:path}` — view single document:
  - Full JSON value (formatted)
  - Metadata (labeled "reported by caller")
  - Revision, timestamps, size
  - Delete button
- [ ] `POST /dashboard/document/{key:path}/delete` — delete a key:
  - Confirmation step
  - Audit log entry
  - **Human-only, not in agent API**
- [ ] `GET /dashboard/audit?cursor=` — audit trail:
  - Which operations, when, by which token (jti)
  - Paginated

**Validation:** All dashboard pages render, CRUD operations work through the UI.

---

### Step 11: Dashboard Styling & UX

**Goal:** Clean, functional, modern UI. Not a design showcase — a control plane.

- [ ] `base.html` — layout with nav (Overview, Browse, Tokens, Audit, Logout)
- [ ] Minimal CSS (Tailwind via CDN or a lightweight custom stylesheet)
- [ ] Responsive layout
- [ ] JSON syntax highlighting for document view (a small JS library or `<pre>` with formatting)
- [ ] Copy-to-clipboard for PAT display
- [ ] Confirmation modals for destructive actions (delete, revoke)

---

### Step 12: Bootstrap Prompt

**Goal:** Ship Appendix D from v2 as a copy-pasteable block.

- [ ] `GET /bootstrap` — returns the bootstrap prompt text (plain text or rendered page)
- [ ] Dashboard includes a "Setup Guide" page with the bootstrap prompt + PAT creation instructions
- [ ] The prompt references the actual deployed API URL (configurable via `BASE_URL`)

---

### Step 13: Structured Logging & Observability

**Goal:** Structured JSON logs to stdout. Key SLIs tracked.

- [ ] `structlog` configured for JSON output
- [ ] Log every API request: method, path, namespace_id (if authed), status_code, latency_ms
- [ ] Key SLIs in logs: p99 latency, error rate, storage growth per namespace
- [ ] `PRAGMA integrity_check` on startup
- [ ] Health endpoint: `GET /health` — returns DB status, uptime

---

### Step 14: Containerization & Deployment

**Goal:** Single Docker container, ready for VPS or Cloud Run.

- [ ] `Dockerfile` — Python 3.12 slim, install deps, copy source, run uvicorn
- [ ] `docker-compose.yml` — service + volume for SQLite + volume for keys
- [ ] `.env.example` — all configuration variables documented
- [ ] Data persistence: SQLite file and RS256 keys on mounted volume
- [ ] `PRAGMA wal_checkpoint` scheduled (or on graceful shutdown)

---

### Step 15: Test Suite

**Goal:** Comprehensive tests covering all API contracts and edge cases.

- [ ] `pytest` + `httpx` for async FastAPI testing
- [ ] `conftest.py` — test database, test client, test account + PAT fixtures
- [ ] Test files:
  - `test_memory_api.py` — all store/retrieve/list success and error paths
  - `test_auth.py` — magic link flow, session management
  - `test_token_service.py` — PAT creation, validation, revocation, expiry, pruning
  - `test_quota.py` — namespace byte quota, document count, document size, metadata size
  - `test_rate_limiter.py` — sliding window, 429 responses, Retry-After header
  - `test_json_canon.py` — canonicalization, NaN/Infinity rejection, sort_keys behavior
  - `test_dashboard.py` — page rendering, CRUD through dashboard

---

## Dependency List (pyproject.toml)

```
fastapi >= 0.115
uvicorn[standard] >= 0.34
pyjwt[crypto] >= 2.9
cryptography >= 44.0
aiosqlite >= 0.20
jinja2 >= 3.1
python-multipart >= 0.0.18
itsdangerous >= 2.2
structlog >= 24.4
pydantic-settings >= 2.7
httpx >= 0.28          # for tests + potential email sending
pytest >= 8.3
pytest-asyncio >= 0.24
```

---

## What Is NOT in Phase 1

Per `strategic-direction.md`, these are explicitly deferred:

- AgentCafe / broker integration (Phase 2)
- MCP tool server (Phase 2)
- Search endpoint (Phase 3)
- Agent-facing delete (Phase 3)
- Per-request broker signatures (Phase 2)
- Account linking / namespace merging (Phase 2)
- WAL archiving to S3 (pre-beta, not Phase 1 code)
- PostgreSQL migration (Phase 4)
- Admin endpoints for namespace migration/freeze (needed for multi-issuer — Phase 2)
- Prefix scoping in tokens (broker concern — Phase 2, PATs get full namespace)

---

## Critical Invariants (Must Be True at All Times)

1. **Namespace isolation at storage layer.** Every query includes `namespace_id` in the WHERE clause. No cross-namespace access possible.
2. **Token validated on every request.** No cached auth, no trust-the-caller.
3. **Canonical JSON is source of truth.** `size_bytes` and revision computed from canonical form.
4. **Audit log never contains values.** Only operation metadata.
5. **PAT displayed once.** Not stored in plaintext after creation.
6. **Delete is human-only.** Not exposed in the agent API.

---

## Estimated Build Order Timeline

| Step | Description | Depends On |
|------|-------------|------------|
| 1 | Project skeleton & database | — |
| 2 | JSON canon & key validation | — |
| 3 | Crypto & token service | 1 |
| 4 | Auth middleware | 3 |
| 5 | Core memory API | 1, 2, 4 |
| 6 | Audit logging | 1 |
| 7 | Rate limiting | 4 |
| 8 | Account system | 1, 3 |
| 9 | PAT management (dashboard) | 3, 8 |
| 10 | Dashboard — memory browser | 5, 8 |
| 11 | Dashboard styling | 10 |
| 12 | Bootstrap prompt | 8, 10 |
| 13 | Logging & observability | 1 |
| 14 | Containerization | All |
| 15 | Test suite | Ongoing, finalized after all |

Steps 1, 2 can run in parallel. Steps 3–7 are the core engine. Steps 8–12 are the human-facing layer. Steps 13–15 are operational readiness.

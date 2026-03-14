# Agent Context — Human Memory

> Read this first. It will save you from reading 50+ pages of design docs.

## What This Is

Human Memory is a standalone API service that gives AI agents persistent, structured, cross-session storage — owned and controlled by the human, not the agent. Think of it as a personal key-value store where agents read and write JSON documents, but the human sees everything, controls access via scoped tokens, and can delete anything.

## Current State

**Phase 1: Complete.** Standalone service with PAT-only auth. 129 tests passing.

**Phase 1.5: Planned, not started.** See `docs/phase-1.5-plan.md`. Adds issuer registration, admin endpoints, FTS5 search, briefing endpoint, MCP tool server, WAL archiving, observability. No broker integration yet.

## Run & Test

```bash
source .venv/bin/activate
uvicorn human_memory.main:app --reload    # starts on :8000
pytest                                     # all 129 tests
pytest tests/unit/                         # unit only
pytest tests/integration/                  # integration only (full HTTP stack)
```

No SMTP needed in dev — magic link tokens returned in the JSON response (`_dev_link` field).

## Critical Invariants (Never Violate These)

1. **Namespace isolation at the storage layer.** Every SQL query includes `namespace_id` in the WHERE clause. No cross-namespace access is possible. This is the #1 security property.
2. **Token validated on every request.** No cached auth, no trust-the-caller. The auth middleware calls `validate_token()` on every request.
3. **Canonical JSON is source of truth.** `size_bytes` and `revision` are computed from `json.dumps(value, separators=(',',':'), sort_keys=True, ensure_ascii=False)`.
4. **Audit log never contains values.** Only operation metadata (key, size, result, token JTI). This is a privacy invariant.
5. **PATs displayed once.** The JWT string is returned at creation and never stored. Only metadata (JTI, name, scopes, timestamps) is persisted.
6. **Delete is human-only.** Exposed in the dashboard, not in the agent API.
7. **Retrieve returns 200 with `found: false`.** Never 404. This is by design (v2 section 6.2).

## Conventions

### Key Format
Regex: `^[a-z0-9][a-z0-9/_-]{2,127}$`. No uppercase, no spaces, no consecutive slashes. Min 3 chars, max 128.

Pattern: `{category}/{project}/{artifact}` — e.g. `travel/miami-2026/plan`

### ID Prefixes
| Prefix | Entity |
|--------|--------|
| `hm_` | Account ID |
| `ns_` | Namespace ID |
| `pat_` | PAT JTI |
| `mem_` | Memory entry ID |
| `sess_` | Session ID |

### Error Response Shape
```json
{"error": "error_code", "detail": "human-readable message", ...extra_fields}
```
Error codes: `invalid_key`, `invalid_json`, `metadata_too_large`, `document_too_large`, `quota_exceeded`, `document_count_exceeded`, `revision_mismatch`, `namespace_frozen`, `scope_insufficient`

### Scopes
Only three: `memory:store`, `memory:retrieve`, `memory:list`. PATs can have any combination. Minimum one.

## Architecture (10 lines)

- **Entry point:** `src/human_memory/main.py` — FastAPI app, lifespan (key gen + DB init), request logging middleware
- **Config:** `src/human_memory/config.py` — all env vars, pydantic-settings, singleton `settings` object
- **Database:** `src/human_memory/database.py` — SQLite WAL, synchronous `sqlite3`, `get_connection()` returns new conn each call
- **Auth middleware:** `src/human_memory/middleware/auth_middleware.py` — Bearer token extraction, `require_scope()` dependency
- **Rate limiter:** `src/human_memory/middleware/rate_limiter.py` — in-memory sliding window, per-namespace per-operation
- **Memory service:** `src/human_memory/services/memory_service.py` — core `store()`, `retrieve()`, `list_keys()`, `delete_key()`. Raises `MemoryOperationError`
- **Token service:** `src/human_memory/services/token_service.py` — `create_pat()`, `validate_token()`, `revoke_token()`. RS256 JWTs
- **Account service:** `src/human_memory/services/account_service.py` — accounts, magic links, sessions
- **Namespace service:** `src/human_memory/services/namespace_service.py` — quota enforcement, namespace stats
- **Audit service:** `src/human_memory/services/audit_service.py` — immutable append-only log

## Database Schema (7 tables)

`accounts`, `memory_entries`, `namespace_status`, `audit_log`, `revoked_tokens`, `personal_access_tokens`, `sessions`

Full DDL in `src/human_memory/database.py` (`SCHEMA_SQL`).

## Files That Matter

| File | Why |
|------|-----|
| `src/human_memory/services/memory_service.py` | Core business logic — store, retrieve, list, delete |
| `src/human_memory/services/token_service.py` | JWT creation and validation |
| `src/human_memory/middleware/auth_middleware.py` | Auth hot path — every request goes through this |
| `src/human_memory/database.py` | Schema DDL, connection management |
| `src/human_memory/config.py` | All configurable settings |
| `src/human_memory/routers/memory.py` | HTTP layer for memory endpoints |
| `tests/conftest.py` | Shared test fixtures — isolated DB, keys, test client, `authed_client` |
| `docs/phase-1.5-plan.md` | Next phase plan (6 steps) |

## Files to Skip

| Path | Why |
|------|-----|
| `docs/design/human-memory-service-design-v1*.md` | Archived, superseded by v2 |
| `docs/design/human-memory-ux-flows.md` | Pending rewrite, not current |
| `docs/design/human-memory-design-notes.md` | Historical review notes (rounds 1-6) |
| `docs/early-proposals/` | Pre-adversarial designs, historical only |
| `docs/reviews/round7/` | Adversarial review, resolved and folded into v2 |
| `docs/reviews/round8/` | Decision-forcing round, all decisions in v2 |
| `docs/reviews/round9/` | Passport contract — paused, waiting on AC design |

If you need the design spec, read `docs/design/human-memory-service-design-v2.md` sections 6 (API), 8 (Storage), and 9 (Keys). Skip the rest unless specifically asked.

## What's Deferred (Don't Build This)

- AgentCafe / broker integration (Phase 2)
- MCP tool server (Phase 1.5 Step 4 — planned but not started)
- Agent-facing delete endpoint (Phase 3)
- Per-request broker signatures (Phase 2)
- Account linking / namespace merging (Phase 2)
- WAL archiving to S3 (Phase 1.5 Step 5)
- PostgreSQL migration (Phase 4)
- Prefix scoping in tokens (Phase 2 — PATs get full namespace access)

## Test Structure

```
tests/
├── conftest.py                          # Shared: isolated_env, test_account, test_pat, client, authed_client
├── unit/
│   ├── test_json_canon.py               # Canonicalization, key validation, metadata validation
│   ├── test_token_service.py            # PAT creation, validation, revocation
│   ├── test_memory_service.py           # Store, retrieve, list, delete at service layer
│   ├── test_account_service.py          # Accounts, magic links, sessions
│   ├── test_rate_limiter.py             # Sliding window rate limiter
│   └── test_email_service.py            # SMTP email service
└── integration/
    └── test_api.py                      # Full HTTP stack: endpoints, auth, scopes,
                                         #   namespace isolation, revoked tokens, quotas
```

Every test gets an isolated SQLite database and fresh RS256 keys via the `isolated_env` autouse fixture.

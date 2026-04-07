# Agent Context — Human Memory

> Read this first. It will save you from reading 50+ pages of design docs.

## What This Is

Human Memory is a standalone API service that gives AI agents persistent, structured, cross-session storage — owned and controlled by the human, not the agent. Think of it as a personal key-value store where agents read and write JSON documents, but the human sees everything, controls access via scoped tokens, and can delete anything.

## Current State

**Phase 1: Complete.** Standalone service with PAT-only auth.

**Phase 1.5: Complete.** (Plan archived in `docs/archive/phase-1.5-plan.md`.)

**Phase 2: Complete.** AgentCafe integration — dual auth (PAT + AC artifact JWT), integration endpoints. See `docs/integration/phase-2-integration-notes.md` for implementation experience.

**PAT Prefix Scoping: Complete.** Tokens can carry optional `prefixes` array restricting access to specific key prefixes. store/retrieve reject with 403; list/search/briefing silently filter. Schema v3 migration.

**Agent User Testing: Complete (S1-S7).** 7 scenarios testing agent behavior with HM. Key finding from S7: sub-agents adopt HM organically from CLAUDE.md; credential delegation is inherent and invisible to orchestrators.

**Adversarial Review: Complete.** Three-reviewer beneficial adversarial review with cross-examination. Surfaced 3 existential concerns, 21 prioritized recommendations. Phase 1 Trust Floor addresses the top-priority items.

**Phase 1 Trust Floor: Complete.** Seven items closing trust gaps from adversarial review: fail-closed `_dev_link` (503 on HTTPS+no-SMTP), SMTP status in `/health`, CSRF on all dashboard POST endpoints (HMAC double-submit), transaction atomicity for `store()`, audit `seq` column for stable pagination, replay guard SQLite persistence, batched `last_used_at` writes. Schema v4 migration.

**Phase 2 (Agent UX): Complete.** Bootstrap prompt consolidation (`GET /bootstrap` returns prompt + endpoint schemas), OpenAPI response models on all memory endpoints, rate limit headers (`X-RateLimit-Limit`, `X-RateLimit-Remaining`), session/revocation cleanup in background loop. 378 tests.

**Phase 3 (Correctness): Complete.** Provenance tracking (schema v5), cross-namespace isolation tests (all 5 ops), `kid` header on PAT JWTs (`hmk-1`), `content_sha256` in store response, FTS5 namespace isolation (`namespace_id UNINDEXED`, schema v6), FTS5 adversarial input tests (19 cases, null byte fix), automated daily backup with pruning, `pip-audit` + Dependabot in CI, `bandit` SAST in CI, `trivy` Docker image scanning before deploy, red team analysis R1-R3 (see `docs/red-team-summary.md`). 436 tests.

**Production Readiness: Complete.** Version 1.0.0. Brokered account model for AC onboarding (nullable email, `account_type` column, schema v7). PAT creation blocked for brokered accounts (403). Magic link login blocked for brokered accounts (403). Setup guide updated with search + briefing endpoints. Per-token usage counts on dashboard (with `idx_audit_token_jti` index, schema v8). `schema_version` in `/health` response. Deployment docs updated for Resend HTTP API. Caddy healthcheck in Docker Compose. 454 tests.

**Batch Retrieve: Complete.** `POST /memory/retrieve-batch` — retrieve up to 50 keys in one request. Rate limiter charges per key (`cost` parameter). Reject-whole-batch on invalid key or prefix violation (no partial results). Deduplication preserving request order. Per-key audit logging. MCP tool `human_memory_retrieve_batch`. Bootstrap + setup guide updated. 474 tests.

**Isolated Agent Testing: In Progress.** `scripts/agent-harness/` — OpenRouter-based harness running agents with verified isolation (no source code access). Three scenarios: S1 (basic adoption), S5 (API comprehension), S6 (natural workflow). S1 complete with `anthropic/claude-sonnet-4`. Key findings: agent adopted HM organically, hit undocumented metadata constraint (fixed), write_file path bug (fixed). S5 and S6 pending (OpenRouter credits). Results in `scripts/agent-harness/results/`.

**AgentCafe Onboarding: Complete.** Published on AC Menu (2026-04-07). Service ID: `human-memory`. 7 actions (store, retrieve, retrieve-batch, list-keys, search, briefing, bootstrap). Jointly verified integration mode. 7-day quarantine (Tier-2 consent on all actions) lifts 2026-04-14. Curated agent-only OpenAPI spec at `docs/openapi-agentcafe.json`. Onboarding experience doc at `docs/integration/ac-onboarding-wizard-notes.md`.

**Active Roadmap:** Six-phase plan synthesizing adversarial review + user testing. Guiding principle: fix trust issues -> validate demand -> then build features. Phases 1 (Trust Floor), 2 (Agent UX), and 3 (Correctness) complete. AC onboarding (originally Phase 5) pulled forward and complete. **Next: Phase 4 (Demand Validation) — isolated agent testing + AC live traffic.**

**Deployed:** https://memory.agentcafe.io — DigitalOcean droplet (Richmond VA), Docker Compose + Caddy TLS. CI + auto-deploy on push to main. Magic link emails via Resend HTTP API (DigitalOcean blocks SMTP ports). Landing page at `/`.
- **Step 1 (Search/FTS5): Complete.** `POST /memory/search` with `memory:search` scope, FTS5 indexing, snippet-only results, namespace isolation, audit logging.
- **Step 2 (Briefing): Complete.** `POST /memory/briefing` with `memory:list` scope, structured summary (counts, quota, top prefixes, recent keys), audit logging. Dashboard refactored to use shared `get_top_prefixes` helper.
- **Step 3 (MCP): Complete.** `POST /mcp` JSON-RPC 2.0 endpoint, `GET /.well-known/mcp.json` discovery. Manual dispatch (SDK transport has mounting bug). 6 tools: store, retrieve, retrieve_batch, list, search, briefing. Scope enforcement per tool.
- **Step 4 (Data Safety & Admin): Complete.** WAL checkpoint on shutdown + background 5-min PASSIVE checkpoint, `POST /admin/backup`, `GET /admin/namespace/{id}/status`, `POST /admin/namespace/{id}/set-writable` (freeze/thaw), enhanced `/health` with uptime/db_size/wal_size/last_checkpoint. Admin auth via `X-Admin-Key` header with timing-safe comparison.
- **Step 5 (Schema Versioning): Complete.** `schema_version` table, `_run_migrations()` with explicit transaction control (DDL rollback on failure), baseline version 1 seeded on fresh/pre-versioning DBs. Migration registry ready for Phase 2 schema changes.
- **Step 6 (Deployment Guide): Complete.** `docs/deployment.md` — Docker Compose + Caddy TLS, required env vars, backup (manual + cron), RS256 key management, upgrade procedure with auto-migration, health checks, monitoring, security checklist.
- **Step 7 (Observability): Complete.** Thread-safe per-operation counters (store, retrieve, list, search, briefing) and per-status counters (2xx, 4xx, 5xx) in request middleware. Exposed in `/health` as `operations` and `status_codes`. Startup banner logs version, DB path, key path, SMTP configured, admin key set, base URL.

**Phase 1.5 completion = Steps 4–6.** Step 7 is nice-to-have. The "standalone service" label requires operational trust (backup, safe upgrades, deployment docs), not just functional completeness.

## Run & Test

```bash
source .venv/bin/activate
uvicorn human_memory.main:app --reload    # starts on :8000
pytest                                     # all 474 tests
pytest tests/unit/                         # unit only
pytest tests/integration/                  # integration only (full HTTP stack)
```

No email config needed in dev — magic link tokens returned in the JSON response (`_dev_link` field).

Push to main auto-deploys (CI runs tests → SSH to droplet → `git pull && docker compose up -d --build`).

## Critical Invariants (Never Violate These)

1. **Namespace isolation at the storage layer.** Every SQL query includes `namespace_id` in the WHERE clause. No cross-namespace access is possible. This is the #1 security property.
2. **Token validated on every request.** No cached auth, no trust-the-caller. The auth middleware validates PATs via `validate_token()` or AC artifacts via `validate_artifact()` on every request.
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
Error codes: `invalid_key`, `invalid_json`, `metadata_too_large`, `document_too_large`, `quota_exceeded`, `document_count_exceeded`, `revision_mismatch`, `namespace_frozen`, `scope_insufficient`, `prefix_not_allowed`, `artifact_invalid`, `artifact_expired`, `artifact_audience_mismatch`, `artifact_issuer_mismatch`, `artifact_subject_unknown`, `artifact_version_unsupported`, `artifact_replay_detected`, `request_hash_mismatch`, `consent_revoked`

### Scopes
Four scopes: `memory:store`, `memory:retrieve`, `memory:list`, `memory:search`. PATs can have any combination. Minimum one.

AC artifact auth maps `human-memory:X` scopes → `memory:X` scopes (e.g. `human-memory:store` → `memory:store`, `human-memory:briefing` → `memory:list`).

## Architecture (10 lines)

- **Entry point:** `src/human_memory/main.py` — FastAPI app, lifespan (key gen + DB init), landing page, request logging middleware
- **Config:** `src/human_memory/config.py` — all env vars, pydantic-settings, singleton `settings` object
- **Database:** `src/human_memory/database.py` — SQLite WAL, synchronous `sqlite3`, `get_connection()` returns new conn each call
- **Auth middleware:** `src/human_memory/middleware/auth_middleware.py` — Dual auth: PAT validation or AC artifact validation, `require_scope()` dependency
- **Artifact service:** `src/human_memory/services/artifact_service.py` — AC artifact JWT validation (11 MUST checks: signature, iss, aud, exp, iat, version, action, request_hash, consent revocation, subject binding, replay)
- **JWKS service:** `src/human_memory/services/jwks_service.py` — Fetches and caches AC's public keys for artifact verification
- **Replay guard:** `src/human_memory/middleware/replay_guard.py` — JTI replay detection, in-memory 60s TTL
- **Service auth:** `src/human_memory/middleware/service_auth.py` — Static credential auth for AC integration endpoints
- **Integration router:** `src/human_memory/routers/integration.py` — account-check, account-create, revoke endpoints
- **Rate limiter:** `src/human_memory/middleware/rate_limiter.py` — in-memory sliding window, per-namespace per-operation
- **Memory service:** `src/human_memory/services/memory_service.py` — core `store()`, `retrieve()`, `list_keys()`, `delete_key()`. Raises `MemoryOperationError`
- **Token service:** `src/human_memory/services/token_service.py` — `create_pat()`, `validate_token()`, `revoke_token()`. RS256 JWTs
- **Account service:** `src/human_memory/services/account_service.py` — accounts, magic links, sessions
- **Namespace service:** `src/human_memory/services/namespace_service.py` — quota enforcement, namespace stats
- **Audit service:** `src/human_memory/services/audit_service.py` — immutable append-only log

## Database Schema (10 tables + 1 FTS)

`accounts` (nullable email, `account_type`: direct/ac_brokered), `memory_entries` (with `created_by_jti`/`last_modified_by_jti` provenance), `namespace_status`, `audit_log`, `revoked_tokens`, `personal_access_tokens`, `sessions`, `schema_version`, `ac_namespace_bindings`, `revoked_consent_refs`, `memory_fts` (FTS5 virtual table with `namespace_id UNINDEXED`)

Full DDL in `src/human_memory/database.py` (`SCHEMA_SQL`).

## Files That Matter

| File | Why |
|------|-----|
| `src/human_memory/services/memory_service.py` | Core business logic — store, retrieve, list, delete |
| `src/human_memory/services/token_service.py` | JWT creation and validation |
| `src/human_memory/middleware/auth_middleware.py` | Auth hot path — dual auth routing (PAT vs AC artifact) |
| `src/human_memory/services/artifact_service.py` | AC artifact JWT validation — security-critical |
| `src/human_memory/database.py` | Schema DDL, connection management, migrations |
| `src/human_memory/config.py` | All configurable settings |
| `src/human_memory/routers/memory.py` | HTTP layer for memory endpoints |
| `src/human_memory/routers/integration.py` | AC integration endpoints (account lifecycle, revocation) |
| `tests/conftest.py` | Shared test fixtures — isolated DB, keys, test client, `authed_client` |
| `docs/integration/phase-2-integration-notes.md` | AC integration experience log — feedback for AC team |
| `docs/integration/ac-onboarding-wizard-notes.md` | AC onboarding wizard experience — feedback for AC team |
| `docs/openapi-agentcafe.json` | Curated agent-only OpenAPI spec for AC Menu onboarding |
| `src/human_memory/utils/csrf.py` | CSRF protection — shared `verify_csrf` dependency used by both auth and dashboard routers |
| `src/human_memory/utils/bootstrap.py` | Bootstrap prompt + endpoint schemas — single source of truth for agent onboarding |
| `scripts/agent-harness/harness.py` | Isolated agent test harness — OpenRouter/OpenAI SDK, sandboxed tools |
| `scripts/agent-harness/scenarios.py` | S1/S5/S6 scenario definitions for agent testing |

## Files to Skip

| Path | Why |
|------|-----|
| `docs/archive/` | All superseded/stale docs. Gitignored, local-only. |
| `docs/reviews/round7/` | Adversarial review, resolved and folded into v2 |
| `docs/reviews/round8/` | Decision-forcing round. Key decisions extracted into "Design Decisions" section above. |
| `docs/reviews/round9/` | Passport contract — paused, waiting on AC design. Key constraint: AC defines integration, not HM. |

If you need the design spec, read `docs/design/service-design-v2.md` sections 6 (API), 8 (Storage), and 9 (Keys). Skip the rest unless specifically asked.

## Design Decisions That Constrain Implementation

These are locked decisions from the design docs and review rounds. **Do not contradict these.** If a plan or feature conflicts with one, the plan is wrong.

### From v2 Design Doc

| Section | Decision | Constraint |
|---------|----------|------------|
| §6.4 | Search gets its own consent level | New `memory:search` scope, NOT `memory:retrieve` |
| §6.4 | Delete is human-only | No `/memory/delete` in agent API |
| §6.3 | List returns metadata only, never values | Discovery endpoints (list, search) never return full document values |
| §6.6 | Missing keys return 200 `found: false` | Never 404 |
| §7.2 | Each operation has a token scope | store→`memory:store`, retrieve→`memory:retrieve`, list→`memory:list`, search→`memory:search` |
| §8.3 | Canonical JSON on every store | `json.dumps(sort_keys=True, separators=(',',':'), ensure_ascii=False, allow_nan=False)` |
| §8.6 | RPO ≤ 1 hour, integrity check on startup + weekly | WAL archiving to S3 required before beta |
| §8.8 | Every operation audited | Audit log for store, retrieve, list, search, briefing. Never values. |
| §13 #5 | List is a medium exfiltration vector | Search is worse — returns snippets. Mitigate with separate scope + audit + rate limits |

### From Round 8 Synthesis (all 6 decisions unanimous)

| Decision | What it means for HM standalone |
|----------|---------------------------------|
| D5: Prefix scoping | **Implemented.** PATs carry optional `prefixes` array. store/retrieve reject (403); list/search/briefing silently filter. Schema v3. Dashboard UI supports prefix input. |
| D6: Email as Phase 1 anchor | `namespace_id` derived from email. Phase 2 introduces internal UUID. |
| G6: Rate limiting | 60 stores/min, 120 retrieves/min, 120 lists/min per namespace. Already implemented. |

### From Round 9 Synthesis (all 6 questions unanimous)

| Decision | What it means for HM standalone |
|----------|---------------------------------|
| All Round 9 decisions | Relate to AC broker integration (Passport Presentation Contract). Implemented in Phase 2 per AC's Service Integration Standard (Artifacts 0, 1, 2). |
| Critical realization | The Passport Contract is an AC document, not an HM document. AC defines integration; HM implements AC's standard. |

### From strategic-direction.md

| Decision | Constraint |
|----------|------------|
| "Do not write v3" | v2 + Round 8 + Round 9 syntheses ARE the design. Don't create new design docs. |
| Phase ordering | Phases 1–3 complete. AC onboarding (Phase 5) pulled forward and complete. Roadmap: Trust Floor (done) -> Agent UX (done) -> Correctness (done) -> Demand Validation (active) -> Platform Readiness -> Scale. |
| Adversarial review principle | Fix trust issues -> Validate demand -> Then build features. Do not build new features before Phase 4 (demand validation) of the action plan. |
| Trust Lever Principle | Prefix scoping is a human-controlled trust lever, not a default restriction. Full namespace access for trusted agents is intentional — narrow scoping is for untrusted/single-purpose agents. Never assume minimal access is more correct than full access. |

## What's Deferred (Don't Build This)

- **Human-proof login** — WebAuthn/passkeys. Critical: adversarial review rated the current email-based auth as the #1 trust gap.
- Agent-facing delete endpoint — Gated behind WebAuthn.
- Account linking / namespace merging.
- Namespace migration / wipe.
- Second broker integration.
- WAL archiving to S3.
- PostgreSQL migration.
- ~~Prefix scoping in tokens~~ **Done** — PATs support optional `prefixes` array (schema v3).
- FTS5 external-content migration.

## Test Structure

```
tests/
├── conftest.py                          # Shared: isolated_env, test_account, test_pat, prefix_scoped_pat, client, authed_client
├── unit/
│   ├── test_json_canon.py               # Canonicalization, key validation, metadata validation
│   ├── test_token_service.py            # PAT creation, validation, revocation, prefix scoping
│   ├── test_memory_service.py           # Store, retrieve, retrieve_batch, list, delete, prefix enforcement at service layer
│   ├── test_search.py                   # FTS5: content extraction, indexing, search, namespace isolation, audit
│   ├── test_briefing.py                 # Briefing: prefixes, recency, empty namespace, audit
│   ├── test_account_service.py          # Accounts, magic links, sessions, brokered accounts
│   ├── test_rate_limiter.py             # Sliding window rate limiter, cost parameter for batch ops
│   ├── test_email_service.py            # SMTP email service, retry logic
│   ├── test_startup_validation.py       # Startup checks (SECRET_KEY, ADMIN_API_KEY)
│   ├── test_admin.py                    # Admin auth, backup, freeze/thaw
│   ├── test_artifact_service.py         # AC artifact JWT validation (19 tests, one per MUST check)
│   ├── test_jwks_service.py             # JWKS fetcher: cache, cooldown, error handling
│   ├── test_replay_guard.py             # JTI replay guard: thread safety, expiry, prune
│   ├── test_schema_migration.py         # Schema v2→v3 migration: AC tables, prefix scoping, token_jti index
│   ├── test_schema_version.py           # Schema versioning system
│   ├── test_bootstrap.py               # Bootstrap prompt content, endpoint schemas, response shape
│   └── test_migration_paths.py          # Migration from v1/v2/v3/v6/v7 → current; prevents startup crashes
└── integration/
    ├── test_api.py                      # Full HTTP stack: endpoints, auth, scopes, prefix scoping,
    │                                    #   namespace isolation, revoked tokens, quotas, search, briefing
    ├── test_mcp.py                      # MCP: JSON-RPC protocol, tools/list, tools/call,
    │                                    #   auth enforcement, scope checking, discovery
    ├── test_admin_api.py                # Admin endpoints, health counters, version
    ├── test_integration_api.py          # AC integration endpoints: account lifecycle, revocation, service auth, brokered accounts
    └── test_ac_auth.py                  # AC artifact auth end-to-end: all memory ops, namespace isolation
```

Every test gets an isolated SQLite database and fresh RS256 keys via the `isolated_env` autouse fixture.

Live end-to-end test: `scripts/live-test.sh` — 20 checks against the deployed instance (requires email for magic link).

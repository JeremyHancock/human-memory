# Phase 1.5: Standalone Feature & Operational Readiness

**Goal:** Make Human Memory a genuinely deployable standalone service. Steps 1–3 made agents smarter (search, briefing, MCP). Steps 4–6 make the service trustworthy — backup, safe upgrades, and a deployment path. Phase 1.5 is done when a technical user other than the author can deploy HM in production with confidence.

**Scope:** HM-internal only. No broker integration, no multi-issuer auth, no AC-specific infrastructure. If AC needs integration hooks later, AC's onboarding process will define them.

**Context:** Several items here (WAL checkpointing, admin basics) were deferred from Phase 1 to ship faster. Search and briefing were pulled forward from later phases because they make agents meaningfully smarter with HM today. Schema versioning and a deployment guide were added to the plan after recognizing that the "standalone service" label requires operational trust, not just functional completeness.

**Design doc traceability:** This plan was audited against v2 §6–§9, §13–§15, Round 8 synthesis, Round 9 synthesis, and `strategic-direction.md`. All constraints below cite their source. The v2 design doc + Round 8/9 syntheses are the spec — this plan is a build order derived from them, not a parallel source of truth.

---

## Build Order

### Step 1: Search (FTS5)

**Why first:** The highest-value standalone feature. Agents currently need exact keys to find memories. Search lets them discover relevant content by meaning, which changes how useful HM is in practice.

**Database changes:**
- FTS5 virtual table for full-text search. **Implementation note:** The design specified the external content pattern (`content=memory_entries, content_rowid=rowid`), but the implementation uses a standalone FTS table with explicit sync on store/delete. This works correctly but stores data twice. Migration to external-content is deferred to Phase 2 (requires schema migration + trigger setup). Current standalone DDL:
  ```sql
  CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
      key, value_text, metadata_text
  );
  ```
- **Content extraction:** `value_text` is a flattened plaintext extraction of `value_json`. Extraction rules:
  - **String values:** included as-is
  - **Object keys:** included (they carry semantic meaning)
  - **Numbers and booleans:** included as their string representation (`1500`, `true`)
  - **Arrays:** each element extracted recursively
  - **Nested objects:** keys and values extracted recursively, flattened
  - **JSON structural characters** (`{`, `}`, `[`, `]`, `:`, `"`, `,`): excluded
  - Extraction happens at index time, stored as space-separated tokens in `value_text`
- Triggers or explicit calls to keep FTS synced on INSERT/UPDATE/DELETE

**API:**
- `POST /memory/search` — `{"query": "...", "limit": 20}` → ranked results with key, snippet, score, revision, size_bytes
- **Search returns snippets, never full document values** (v2 §6.3 principle: discovery endpoints don't return values). Agent must call `retrieve` for the full document. This is also a consent boundary — `memory:search` ≠ `memory:retrieve`.
- Namespace-isolated: query always includes `namespace_id` filter via JOIN with `memory_entries`
- Rate limit: same as retrieve (120/min)

**Security notes (v2 §13 Risk #5):**
- Search is a larger exfiltration vector than `list` — it returns content snippets, not just key names. Mitigations:
  - Separate `memory:search` scope (human must explicitly grant)
  - Snippet-only results (not full values)
  - Audit logging of every search query and result count
  - Rate limiting (120/min)
- **Forward-compat with prefix scoping (Round 8 D5):** When broker tokens with `prefixes` claims arrive in Phase 2, search results must be silently filtered to authorized prefixes — same as the `list` silent filtering requirement. Design the search query to accept a prefix filter from the auth layer.

**Scope:** `memory:search` (new scope). The v2 design doc (§6.4) explicitly requires search to have "its own consent level" because search changes the product from state retrieval to discovery, increasing exfiltration surface. Existing PATs won't have this scope — humans must explicitly grant it when creating or updating tokens.

**Bootstrap prompt update:** Add search to the agent instruction set.

**Audit logging:** Search operations must be logged via `audit_service` — query text (not results), result count, namespace_id, token_jti. Consistent with v2 §8.8 (every operation audited).

**Tests:** Indexing on store, deindexing on delete, FTS rebuild, namespace isolation in search results, content extraction quality (numbers, nested objects, arrays), snippet generation, ranking, audit log entries created for searches, search does not return full values.

### Step 2: Briefing Endpoint

Namespace summary for context injection — an agent calls this first to understand what's in memory.

**API:**
- `POST /memory/briefing` — returns structured summary:
  - `total_documents`, `total_bytes`, `last_activity` (timestamp)
  - `top_prefixes`: list of `{prefix, count}` (max 20, derived by splitting keys on `/`)
  - `recent_keys`: last 10 updated keys with revision and updated_at
  - `quota`: `{used_bytes, max_bytes, used_documents, max_documents}`
- Scope: `memory:list` (briefing is a form of listing)
- Designed for system prompt injection — response is compact and structured

**Note:** This overlaps with the dashboard overview's data. Refactor `namespace_service.get_namespace_usage()` and the dashboard's prefix aggregation into shared helpers to avoid duplicating SQL.

**Bootstrap prompt update:** Add briefing to the self-briefing pattern instructions.

**Audit logging:** Briefing requests logged via `audit_service` — operation "briefing", namespace_id, token_jti. Consistent with v2 §8.8.

**Tests:** Accuracy of counts, prefix aggregation correctness, recency sorting, empty namespace case, audit log entries created for briefing requests.

### Step 3: MCP Tool Server

Expose Human Memory as a native MCP tool server. Any MCP-compatible client (Claude Desktop, Windsurf, etc.) can connect directly.

**Protocol (MCP spec 2025-03-26):**
- MCP uses **JSON-RPC 2.0**, NOT custom REST endpoints
- Transport: **Streamable HTTP** — client POSTs JSON-RPC to a single endpoint; server responds with JSON-RPC (or SSE for streaming)
- Lifecycle: `initialize` handshake with capability negotiation is required
- Discovery: `tools/list` returns available tools; `tools/call` executes them
- Auth: Bearer token in HTTP Authorization header (Bearer PATs are compatible)

**Implementation:**
- Single endpoint: `POST /mcp` — handles all JSON-RPC 2.0 messages
- Supported methods:
  - `initialize` → returns server info + capabilities (tools)
  - `tools/list` → returns tool schemas for store, retrieve, list, search, briefing
  - `tools/call` → dispatches to the appropriate service function, returns result
  - `notifications/initialized` → client confirms init (no response needed)
  - `ping` → keepalive
- `GET /.well-known/mcp.json` — static discovery metadata (server name, endpoint URL, supported transport)

**Tool definitions (JSON Schema for each):**
- `human_memory_store` — key (required), value (required), metadata (optional), if_revision (optional)
- `human_memory_retrieve` — key (required)
- `human_memory_list` — prefix (optional), cursor (optional), limit (optional)
- `human_memory_search` — query (required), limit (optional)
- `human_memory_briefing` — (no params)

**Auth:** Same Bearer PAT. Extracted from HTTP Authorization header on the `/mcp` POST request. Applied to every `tools/call` dispatch.

**Dependencies:** `mcp` Python SDK (`pip install "mcp[cli]"`) provides `FastMCP` for clean tool registration. Alternatively, implement the JSON-RPC 2.0 dispatch manually (~200 lines) to avoid the dependency. **Recommend using the SDK** — it handles protocol negotiation, capability advertisement, and schema generation automatically.

**Tests:** JSON-RPC protocol compliance, `tools/list` returns correct schemas, `tools/call` dispatches correctly, auth enforcement on tool calls, initialize handshake, unknown method returns proper JSON-RPC error.

### Step 4: Data Safety & Admin

**Why this is next, not last:** Steps 1–3 made agents smarter. Step 4 makes the service trustworthy. Without backup, WAL checkpointing, and namespace controls, the "standalone service" label is aspirational — the data can't survive a bad restart. This is the minimum bar for telling another person to deploy HM with real data.

**WAL checkpointing (do first — prevents data loss):**
- WAL checkpoint on graceful shutdown (add to FastAPI lifespan shutdown hook)
- Background WAL checkpoint timer: `PRAGMA wal_checkpoint(PASSIVE)` every 5 minutes via `asyncio` background task started in lifespan. Ensures WAL doesn't grow unbounded and recent writes are flushed to the main DB file. This is not S3 archiving — it's basic SQLite hygiene that makes file-level backups reliable.

**Admin endpoints** (all require `ADMIN_API_KEY` header, not bearer tokens):
- `POST /admin/backup` — triggers `PRAGMA wal_checkpoint(TRUNCATE)` + copies DB to configurable backup path
- `GET /admin/namespace/{id}/status` — writable, migration_state, doc count, bytes
- `POST /admin/namespace/{id}/set-writable` — freeze/thaw a namespace

**WAL integrity:**
- `PRAGMA integrity_check` on startup — **already exists in `init_database()`** ✓
- `PRAGMA integrity_check` periodically (v2 §8.6: "on startup and weekly"). Run via admin endpoint or background timer.
- Enhanced health endpoint: DB file size, WAL file size, last checkpoint time, uptime

**Config:**
- New env var: `ADMIN_API_KEY` (required in production, optional in dev)

**What's NOT in Phase 1.5:** Automated WAL archiving to S3. v2 §8.6 specifies "WAL archived to object storage every 5 minutes" and `strategic-direction.md` OQ-17 says "documented + tested before beta." Phase 1.5 delivers the manual backup procedure, background checkpointing, and admin endpoint; automated archiving is required before beta but not in this phase.

**Tests:** Backup creates a valid copy, graceful shutdown checkpoints WAL, background checkpoint timer runs on schedule, admin endpoints reject requests without valid API key, freeze blocks writes but allows reads.

### Step 5: Schema Versioning

**Why now:** The database has 8 tables. Schema changes are inevitable (Phase 2 adds issuer tables, prefix scoping columns, etc.). Adding migration infrastructure while there are few or no production databases is trivial. Adding it after real users have data they can't lose is a support nightmare.

**Implementation:**
- New table:
  ```sql
  CREATE TABLE IF NOT EXISTS schema_version (
      version INTEGER PRIMARY KEY,
      applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
  );
  ```
- On startup, `init_database()` checks current schema version and runs any unapplied migrations sequentially.
- Migrations are Python functions in a list/registry (not separate SQL files — keeps it simple for a single-container service).
- Current schema is version 1. Insert `(1, now)` on fresh databases after creating all tables.
- Each migration is idempotent and wrapped in a transaction.

**Tests:** Fresh DB gets version 1, missing version table triggers migration from scratch, migrations run in order, partial migration failure rolls back cleanly.

### Step 6: Production Deployment Guide

**Why this is in the plan:** A standalone service that can't be deployed by anyone other than the author isn't standalone. This is not aspirational documentation — it's the minimum information needed to go from `git clone` to running in production.

**Contents (one page, `docs/deployment.md`):**
- Docker Compose example with Caddy for automatic TLS
- Required env vars for production (`SECRET_KEY`, `ADMIN_API_KEY`, `SMTP_HOST`/`SMTP_USERNAME`/`SMTP_PASSWORD`, `BASE_URL`)
- Backup cron example: `curl -H "X-Admin-Key: ..." https://your-domain/admin/backup`
- Where the DB file lives in the container, how to mount a persistent volume
- RS256 key management: auto-generated on first run, how to persist across container rebuilds
- Upgrade procedure: pull new image, container restart applies schema migrations automatically (depends on Step 5)

**Depends on:** Steps 4 and 5 (backup endpoint and schema migrations must exist to document them).

**No tests.** This is documentation.

### Step 7: Observability Upgrades (optional)

Structured logging → queryable operational metrics. **This step is genuinely optional.** Structured logging already captures per-request info. These upgrades are nice-to-have for operators, but do not block anyone from deploying or trusting the service.

**Implementation:**
- In-memory counters (thread-safe `collections.Counter`):
  - Per-operation: `store_count`, `retrieve_count`, `list_count`, `search_count`, `briefing_count`
  - Per-status: `status_2xx`, `status_4xx`, `status_5xx`
- Enhanced `/health` endpoint returns: version, uptime, operation counts, error counts, DB size
- Startup banner: version, config summary (DB path, key path, SMTP configured?, admin key set?)

**What's NOT in Phase 1.5:** Latency percentile histograms. Structured logging already captures per-request latency — percentiles can be computed from log aggregation.

**Tests:** Counters increment correctly, health endpoint returns expected fields, startup banner logs.

---

## Dependencies

| Package | Purpose | Required? |
|---------|---------|-----------|
| `mcp[cli]` | MCP SDK for Python (FastMCP, JSON-RPC dispatch) | Recommended for Step 3 |
| FTS5 | SQLite extension for full-text search | Built into Python 3.12's sqlite3 module (verify at build time) |

**FTS5 availability note:** FTS5 is compiled into the default Python 3.12 sqlite3 module on macOS and most Linux distributions. Verify with: `python -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(x)')"`. If unavailable, the Docker image must use a Python build with FTS5 enabled.

---

## Build Order Timeline

| Step | Description | Depends On | Why This Order | Status |
|------|-------------|------------|----------------|--------|
| 1 | Search (FTS5) | Phase 1 storage | Highest standalone value for agents | **Complete** |
| 2 | Briefing endpoint | Phase 1 API | Independent of Step 1, high agent value | **Complete** |
| 3 | MCP tool server | Steps 1, 2 | MCP should advertise all tools including search + briefing | **Complete** |
| 4 | Data safety & admin | Phase 1 | Can't call it a standalone service without backup and WAL safety | **Complete** |
| 5 | Schema versioning | Phase 1 | Must exist before any production DB; blocks upgrade story | **Complete** |
| 6 | Production deployment guide | Steps 4, 5 | Documents backup + migration; the "how to actually deploy this" page | **Complete** |
| 7 | Observability upgrades | None | Optional polish; structured logging already covers basics | **Complete** |

**All steps are complete.** Steps 1–3 delivered agent features (search, briefing, MCP). Steps 4–6 delivered operational trust (backup, schema versioning, deployment guide). Step 7 added observability (counters, enhanced health).

### Phase 1.5 completion criteria

Phase 1.5 is done when Steps 4–6 are complete. At that point, a technical user can deploy HM in production, back up their data, upgrade safely, and understand how to operate it. Step 7 is nice-to-have and can be done incrementally at any time.

---

## What's Deferred to Phase 2 (AC Integration)

These will be defined by AC's onboarding process, not pre-built by HM:

- Issuer registration / multi-issuer auth
- Namespace migration between issuer-controlled namespaces
- Namespace wipe (admin-level destructive operation)
- Broker token validation
- Per-request signed artifacts (Round 9 Q5)
- Account linking / namespace merging
- Prefix scoping in tokens (Round 8 D5 — search must be forward-compatible with this)
- Automated WAL archiving to S3 (required before beta per v2 §8.6)
- FTS5 external-content migration — current standalone table works but duplicates data; migrate to `content=memory_entries, content_rowid=rowid` with triggers (requires schema migration v1→v2)

---

## Decisions Made in This Plan

| Decision | Rationale | Reversible? |
|----------|-----------|-------------|
| Search as Step 1 (not issuer registration) | Standalone value over integration prep. Pulled from Phase 3 (v2 §15) / Phase 3+ (strategic-direction.md). | Yes — order is flexible |
| New `memory:search` scope (not `memory:retrieve`) | v2 §6.4: search needs its own consent level — discovery ≠ retrieval | No — design decision from v2 |
| Use MCP Python SDK (not hand-rolled JSON-RPC) | Protocol correctness, schema generation, future-proof | Yes — SDK is a thin wrapper |
| Admin endpoints scoped to basics (backup, status, freeze) | Full admin suite deferred until AC defines integration needs | Yes — additive |
| Defer issuer registration to Phase 2 | AC should define its own integration surface | Yes — additive |
| Defer latency histograms | Structured logs already capture per-request latency | Yes — add later |
| Defer automated S3 WAL archiving | Requires object storage dependency; manual backup sufficient for now. Required before beta (v2 §8.6). | Yes — add pre-beta |
| FTS5 content extraction (not raw JSON indexing) | Raw JSON indexing produces garbage search results | No — must be correct from the start |
| Background WAL checkpoint timer (5 min) | Basic SQLite hygiene; makes file-level backups reliable without S3 dependency. Closes the gap between "manual backup exists" and "RPO is defensible." | Yes — interval is tunable |
| Schema versioning before production | Adding migration infrastructure with 0 production DBs is trivial; adding it later is a support burden. Phase 2 will add tables and columns. | No — must exist before first production deploy |
| Deployment guide as a plan step (not an afterthought) | A standalone service that only the author can deploy isn't standalone. This is the minimum bar for the anchor store claim. | Yes — content is additive |
| Observability is optional | Structured logging already captures per-request data. Counters and enhanced health are nice but don't block deployment or trust. | Yes — add anytime |
| Phase 1.5 completion = Steps 4–6 | Steps 1–3 delivered agent features. Steps 4–6 deliver operational trust. The "standalone service" label requires both. Step 7 is excluded from the completion criteria. | Yes — criteria can be revised |

# Phase 1.5: Production-Ready Independent Service

**Goal:** Make Human Memory robust enough that AC can onboard it as the first test case for their Service Integration Standard. HM must prove it works as a fully independent service before broker integration begins.

**Context:** AC team wants to stress test onboarding HM. Everything in this phase is HM-internal — no AC dependency.

**Scope note:** Several items here (admin endpoints, issuer registration, WAL archiving, observability) were listed in v2 §15 Phase 1 but deferred during initial implementation to ship a working PAT-only service faster. They are not new scope — they are Phase 1 completion items. Search (v2 Phase 3) and briefing (v2 Phase 2) are deliberately pulled forward because they increase HM's value as a standalone service for the AC onboarding test.

---

## Build Order

### Step 1: Issuer Registration & Admin Foundation

**Why first:** This is the foundational change that AC needs to onboard HM. AC must be able to register itself as an issuer and inspect namespace state. The issuer table also changes the auth middleware, which all other features depend on.

**Database changes:**
- New `issuers` table: `issuer_id` (PK), `name`, `public_key_pem`, `allowed_scopes_json`, `active` (bool), `created_at`
- Auto-register `human-memory` as the built-in PAT issuer on startup (inserts into `issuers` with HM's own public key)

**Auth middleware change:**
- `validate_token` checks `iss` claim against `issuers` table
- Unknown issuer → 401 `unknown_issuer`
- Disabled issuer (`active = 0`) → 401 `issuer_disabled`
- PATs continue to work because `human-memory` is a registered issuer
- **Migration risk:** This changes the hot path for every API request. Must be backward-compatible — existing PATs with `iss: "human-memory"` must validate identically before and after.

**Admin endpoints** (all require `ADMIN_API_KEY` header, not bearer tokens):
- `POST /admin/issuers` — register a new issuer (id, name, public_key_pem, allowed_scopes)
- `GET /admin/issuers` — list registered issuers
- `DELETE /admin/issuers/{id}` — deactivate an issuer (soft delete, sets `active = 0`)
- `POST /admin/namespace/{id}/set-writable` — freeze/thaw a namespace
- `GET /admin/namespace/{id}/status` — writable, migration_state, doc count, bytes
- `POST /admin/namespace/migrate` — move all entries from old → new namespace_id
- `DELETE /admin/namespace/{id}` — full wipe (audit entries retained)
- `POST /admin/backup` — triggers WAL checkpoint + copies DB to configurable backup path

**Config:**
- New env var: `ADMIN_API_KEY` (required in production, optional in dev)

**Tests:**
- PATs still validate after issuer table exists (backward-compat regression test)
- Unknown issuer rejected
- Disabled issuer rejected
- Freeze blocks writes but allows reads
- Migration moves all data atomically
- Wipe removes entries but retains audit log
- Issuer CRUD operations
- Admin endpoints reject requests without valid API key

### Step 2: Search (FTS5)

Pulled forward from Phase 3 (v2 §15). High-value for agents — find relevant memories without knowing exact keys.

**Database changes:**
- FTS5 virtual table using external content pattern (keeps FTS index synced with `memory_entries`):
  ```sql
  CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
      key, value_text, metadata_text,
      content=memory_entries, content_rowid=rowid
  );
  ```
- **Content extraction:** `value_text` is a flattened plaintext extraction of `value_json` (keys and string values only, no JSON structural characters). This prevents searches matching on `{`, `"`, `:` etc. Extraction happens at index time.
- Triggers or explicit calls to keep FTS synced on INSERT/UPDATE/DELETE

**API:**
- `POST /memory/search` — `{"query": "...", "limit": 20}` → ranked results with key, snippet, score, revision, size_bytes
- Namespace-isolated: query always includes `namespace_id` filter via JOIN with `memory_entries`
- Rate limit: same as retrieve (120/min)

**Scope decision — `memory:search` vs `memory:retrieve`:**
- v2 §14 says search may need a "separate consent level"
- **Decision for Phase 1.5:** Use `memory:retrieve` scope. Search is a form of retrieval. Adding a new scope now would break existing PATs. If a separate consent level is needed later (broker prefix-scoped tokens), it can be added as `memory:search` in Phase 2 without breaking the `memory:retrieve` path.

**Bootstrap prompt update:** Add search to the agent instruction set.

**Tests:** Indexing on store, deindexing on delete, FTS rebuild, namespace isolation in search results, content extraction quality, snippet generation, ranking.

### Step 3: Briefing Endpoint

Pulled forward from Phase 2 (v2 §15). Namespace summary for context injection — an agent calls this first to understand what's in memory.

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

**Tests:** Accuracy of counts, prefix aggregation correctness, recency sorting, empty namespace case.

### Step 4: MCP Tool Server

Expose Human Memory as a native MCP tool server using the actual MCP protocol specification (2025-03-26).

**Protocol reality check (from the spec):**
- MCP uses **JSON-RPC 2.0**, NOT custom REST endpoints
- Transport: **Streamable HTTP** — client POSTs JSON-RPC to a single endpoint; server responds with JSON-RPC (or SSE for streaming)
- Lifecycle: `initialize` handshake with capability negotiation is required
- Discovery: `tools/list` returns available tools; `tools/call` executes them
- Auth: Bearer token in HTTP Authorization header (MCP recommends OAuth 2.1, but Bearer PATs are compatible)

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

### Step 5: WAL Archiving & Integrity

Operational readiness for real user data. Per v2 §8.6: "RPO ≤ 1 hour, RTO ≤ 4 hours."

**Implementation:**
- `PRAGMA integrity_check` on startup — **already exists in `init_database()`** ✓
- WAL checkpoint on graceful shutdown (add to FastAPI lifespan shutdown hook)
- Enhanced health endpoint: DB file size, WAL file size, last checkpoint time, uptime
- `POST /admin/backup` (added in Step 1) triggers `PRAGMA wal_checkpoint(TRUNCATE)` + file copy
- Document the backup/restore procedure in README

**What's NOT in Phase 1.5:** Automated 5-minute WAL archiving to S3. That requires an object storage dependency and a background scheduler. Document the manual backup procedure now; automate in pre-production.

**Tests:** Integrity check passes on clean DB, backup creates a valid copy that can be opened independently, graceful shutdown checkpoints WAL.

### Step 6: Observability Upgrades

Structured logging → queryable operational metrics.

**Implementation:**
- In-memory counters (thread-safe `collections.Counter`):
  - Per-operation: `store_count`, `retrieve_count`, `list_count`, `search_count`, `briefing_count`
  - Per-status: `status_2xx`, `status_4xx`, `status_5xx`
- Enhanced `/health` endpoint returns: version, uptime, operation counts, error counts, DB size, registered issuer count
- Startup banner: version, config summary (DB path, key path, SMTP configured?, admin key set?), registered issuers
- Per-namespace storage tracking already exists via `/admin/namespace/{id}/status` (Step 1)

**What's NOT in Phase 1.5:** Latency percentile histograms (p50/p95/p99). These require either a time-series library or a custom streaming percentile implementation. The structured logging already captures per-request latency — percentiles can be computed from log aggregation. Defer the in-process histogram to avoid unnecessary complexity.

**Tests:** Counters increment correctly, health endpoint returns expected fields, startup banner logs.

---

## Dependencies

| Package | Purpose | Required? |
|---------|---------|-----------|
| `mcp[cli]` | MCP SDK for Python (FastMCP, JSON-RPC dispatch) | Recommended for Step 4 |
| FTS5 | SQLite extension for full-text search | Built into Python 3.12's sqlite3 module (verify at build time) |

**FTS5 availability note:** FTS5 is compiled into the default Python 3.12 sqlite3 module on macOS and most Linux distributions. Verify with: `python -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(x)')"`. If unavailable, the Docker image must use a Python build with FTS5 enabled.

---

## What This Enables for AC

After Phase 1.5, HM offers AC:
1. **Issuer registration** — AC can register itself as an issuer (via admin API) before the full Passport Contract spec is finalized. This is the literal first step in onboarding.
2. **Admin API** — AC can query namespace status, freeze namespaces, and inspect the service's operational state.
3. **MCP discovery** — AC (or any MCP client) can auto-discover HM's tool capabilities via the standard MCP protocol.
4. **Search** — Agents routed through AC get semantic key discovery, a differentiator over raw key-based access.
5. **Briefing** — Context injection for AC's agent orchestration layer. Agents self-orient before acting.
6. **Operational maturity** — Backup, integrity checks, observability prove HM is production-grade and ready for real user data.

---

## Build Order Timeline

| Step | Description | Depends On | Why This Order |
|------|-------------|------------|----------------|
| 1 | Issuer registration + admin endpoints | Phase 1 | Foundation — changes auth middleware, AC needs this first |
| 2 | Search (FTS5) | Phase 1 storage | New capability, independent of Step 1 |
| 3 | Briefing endpoint | Phase 1 API | New capability, independent of Steps 1–2 |
| 4 | MCP tool server | Steps 2, 3 | MCP should advertise all tools including search + briefing |
| 5 | WAL archiving & integrity | Phase 1 storage | Operational readiness |
| 6 | Observability upgrades | All | Polish, can be incremental |

**Step 1 is sequential** — it changes the auth hot path and must be verified before other work proceeds. **Steps 2–3 can run in parallel** after Step 1 lands. **Step 4 depends on 2–3** so the MCP tool list is complete. **Steps 5–6** are operational polish and can be interleaved.

---

## Decisions Made in This Plan

| Decision | Rationale | Reversible? |
|----------|-----------|-------------|
| Pull search from Phase 3 to Phase 1.5 | High agent value, self-contained, no external deps | Yes — additive endpoint |
| Pull briefing from Phase 2 to Phase 1.5 | Enables AC's orchestration layer | Yes — additive endpoint |
| Use `memory:retrieve` scope for search (not new `memory:search`) | Avoids breaking existing PATs; can add `memory:search` later | Yes — additive |
| Use MCP Python SDK (not hand-rolled JSON-RPC) | Protocol correctness, schema generation, future-proof | Yes — SDK is a thin wrapper |
| Defer latency histograms | Structured logs already capture per-request latency | Yes — add later |
| Defer automated S3 WAL archiving | Requires object storage dependency; manual backup sufficient for now | Yes — add pre-production |
| FTS5 content extraction (not raw JSON indexing) | Raw JSON indexing produces garbage search results | No — must be correct from the start |

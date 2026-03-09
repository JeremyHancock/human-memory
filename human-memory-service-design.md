# Human Memory Service — Guiding Design Doc

**Date:** March 8, 2026
**Owner:** Jeremy
**Status:** Synthesized from contributions by Claude, ChatGPT, and Grok

---

## 1. Vision & Purpose

Human Memory is a standalone, production-grade service that provides **human-owned persistent state for agents**.

It is private workflow memory that survives across sessions, across agents, across LLM providers, and across machines — while remaining under explicit human control.

**Why this service matters:**
- Every autonomous agent dies without memory. Today they lose everything when the context window ends or the process is killed.
- Persistent, human-scoped, cross-session memory is genuinely missing from the open web and from local device storage.
- It naturally requires human consent for access — making it a strong fit for any authorization-aware agent platform.
- It creates recurring agent traffic because agents need to remember things on every run.
- Zero third-party API dependencies — self-hosted, self-contained.

This is **not** chat history. It is **not** a second-brain app for humans. It is infrastructure that lets ephemeral agents hand real workflow state to their future selves or to other agents, under explicit, revocable human control.

**Naming convention:** The service name is "Human Memory" everywhere — in API docs, consent text, dashboards, and marketing. The human-owned framing is the product positioning, not marketing garnish.

---

## 2. Core Principles

1. **Human-owned, never agent-owned.** Every memory namespace belongs to a human account, not to an agent identity. Agent identity remains out of scope; authorization is bearer-based.
2. **JSON-first, additive forever.** MVP supports JSON documents only. Blob/file support is additive later.
3. **API-mediated access only.** All reads and writes go through the service's authenticated API with audit logging. Callers never touch the storage layer directly.
4. **Private data requires human consent even for reads.** `retrieve` and `list` are lower risk than `delete`, but they still operate on private human-scoped data. All four operations should require human consent.
5. **Content-neutral at the service layer.** The memory service does not curate, filter, or moderate stored data.
6. **Agent-usable contracts beat cleverness.** No ambiguous responses, no overloaded hidden behavior, no unbounded result sets, and no silent last-write-wins without revision checks.
7. **Standalone by design.** Human Memory is a separate service with its own repo, its own deployment, and its own API. It can be consumed by any authorized caller.

---

## 3. Namespace Isolation Model

### 3.1 Opaque Subject Identifier (mandatory)

The memory service must **never** see human identity directly.

Every API call includes a `subject_id` — a stable, opaque identifier representing a human's memory namespace. The calling system is responsible for mapping its own human accounts to these identifiers before calling the memory service.

**Requirements:**
- No email, username, raw human ID, or other human-readable identifier may appear in memory service API calls or storage.
- The `subject_id` should be derived via HMAC or similar non-reversible method so that even if the memory database leaks, it cannot be mapped back to human accounts without the caller's signing key.
- The mapping from human account to `subject_id` must be **deterministic, stable, and versioned** for the same namespace.
- The memory service stores and retrieves only by `subject_id`.
- This contract must be **integration-tested**, because any drift in subject mapping can strand or cross-wire user memory.

### 3.2 Cross-Agent Access Within a Namespace

- Agent A (authorized by Alice) writes key `travel/miami-trip`. Agent B (also authorized by Alice) can read `travel/miami-trip`. This is the intended "agent handoff" use case.
- Agent C (authorized by Bob) cannot see Alice's namespace. Namespace isolation is absolute.
- If Alice revokes her authorization, all agents lose access to her namespace. The data persists but is inaccessible until new authorization is granted.

---

## 4. API Contract

The Human Memory Service exposes four operations via a REST API. All requests require authentication and a valid `subject_id` (see §3.1). The `subject_id` is provided by the caller — the service trusts it as the namespace partition key.

### 4.1 `POST /memory/store`

Create or replace a JSON document at an exact key in the human's namespace.

**Request body:**

```json
{
  "subject_id": "hmac_opaque_abc123",
  "key": "travel/miami-trip-2026/notes",
  "value": {
    "hotel_candidates": ["Oceanview", "Seabreeze"],
    "budget": 1500
  },
  "if_revision": 3
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `subject_id` | string | yes | Opaque namespace identifier for the human. |
| `key` | string | yes | Document key. Must match `^[a-z0-9][a-z0-9/_-]{2,127}$`. |
| `value` | object | yes | JSON document to store (max 256 KB serialized). |
| `if_revision` | integer | no | Optimistic concurrency check. If provided, store succeeds only when the current revision matches. Omit for unconditional write. |

**Success response (200):**

```json
{
  "status": "stored",
  "key": "travel/miami-trip-2026/notes",
  "revision": 4,
  "size_bytes": 1248
}
```

**Consent requirement:** Medium risk. Should require human consent.
**Suggested rate limit:** 60/minute per namespace.

### 4.2 `POST /memory/retrieve`

Retrieve a document by exact key. Returns 200 with `found: false` for missing keys (never 404).

**Request body:**

```json
{
  "subject_id": "hmac_opaque_abc123",
  "key": "travel/miami-trip-2026/notes"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `subject_id` | string | yes | Opaque namespace identifier. |
| `key` | string | yes | Exact key to fetch. |

**Success response (200) — found:**

```json
{
  "found": true,
  "key": "travel/miami-trip-2026/notes",
  "revision": 4,
  "value": {
    "hotel_candidates": ["Oceanview", "Seabreeze"],
    "budget": 1500
  },
  "size_bytes": 1248,
  "updated_at": "2026-03-08T15:13:00Z"
}
```

**Success response (200) — not found:**

```json
{
  "found": false,
  "key": "travel/miami-trip-2026/notes"
}
```

**Consent requirement:** Low risk. Should still require human consent (private data).
**Suggested rate limit:** 120/minute per namespace.

### 4.3 `POST /memory/list`

List keys in the human's namespace with optional prefix filter and cursor-based pagination. Returns **metadata only — never document values.**

**Request body:**

```json
{
  "subject_id": "hmac_opaque_abc123",
  "prefix": "travel/",
  "limit": 50,
  "cursor": null
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `subject_id` | string | yes | Opaque namespace identifier. |
| `prefix` | string | no | Key prefix filter. |
| `limit` | integer | no | Page size. Default 50, max 200. |
| `cursor` | string | no | Pagination cursor from a previous response. |

**Success response (200):**

```json
{
  "keys": [
    {
      "key": "travel/miami-trip-2026/notes",
      "revision": 4,
      "size_bytes": 1248,
      "updated_at": "2026-03-08T15:13:00Z"
    }
  ],
  "next_cursor": null
}
```

**Consent requirement:** Low risk. Should still require human consent (private data).
**Suggested rate limit:** 120/minute per namespace.

### 4.4 `POST /memory/delete`

Permanently delete a document by exact key. Optional revision check supported.

**Request body:**

```json
{
  "subject_id": "hmac_opaque_abc123",
  "key": "travel/miami-trip-2026/notes",
  "if_revision": 4
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `subject_id` | string | yes | Opaque namespace identifier. |
| `key` | string | yes | Exact key to delete. |
| `if_revision` | integer | no | Optimistic concurrency check. If provided, delete succeeds only when the current revision matches. |

**Success response (200):**

```json
{
  "status": "deleted",
  "key": "travel/miami-trip-2026/notes",
  "deleted_revision": 4
}
```

**Consent requirement:** High risk. Should require explicit per-action human consent. Blanket authorization grants should not cover delete.
**Suggested rate limit:** 10/minute per namespace.

### 4.5 Contract Notes

- **All four operations should require human consent** because all four operate on private human-scoped memory. The calling system is responsible for obtaining and enforcing consent — the memory service declares the requirement, not the mechanism.
- **`list` returns metadata only**, never document values. This prevents mass exfiltration and token blowups.
- **`delete` is exact-key only** and is the highest-risk operation. Calling systems should require explicit per-action consent for delete even when other operations are pre-authorized.
- **Missing keys return 200** with `{"found": false, "key": "..."}`, never 404. Reserve 404 for genuinely unknown routes.
- **Invalid keys receive 422** with a clear error message describing the validation rule.
- **Revision numbers** are monotonically incrementing integers returned on every write. They enable optimistic concurrency via `if_revision` on `store` and `delete`. Omitting `if_revision` is explicit last-write-wins. Providing it and mismatching returns 409.
- **All endpoints use POST** because every call includes a `subject_id` in the body and may mutate state or access private data. GET is inappropriate for these operations.

### 4.6 Key Validation Rules

Keys must match `^[a-z0-9][a-z0-9/_-]{2,127}$`:
- **3–128 characters**, lowercase alphanumeric, hyphens, underscores, and forward slashes.
- Must start with a lowercase letter or digit.
- Forward slashes enable **path-style prefix organization** (e.g. `travel/miami-trip-2026/notes`).
- No uppercase (reduces ambiguity), no dots (prevents path traversal), no whitespace, no null bytes, no leading slash, no consecutive slashes.

### 4.7 Error Responses

| HTTP Status | Error Code | When |
|-------------|------------|------|
| 409 | `revision_mismatch` | `if_revision` provided but doesn't match current revision. Response includes `expected` and `actual`. |
| 413 | `quota_exceeded` | Namespace byte quota exceeded. Response includes `used_bytes` and `limit_bytes`. |
| 413 | `document_too_large` | Single document exceeds size limit. Response includes `size_bytes` and `limit_bytes`. |
| 422 | `invalid_key` | Key does not match validation pattern. |
| 422 | `invalid_request` | Missing required fields or malformed JSON. |

---

## 5. Human Consent Model

The memory service operates on private human data. The calling system is responsible for obtaining human consent before invoking operations. The service declares consent requirements per operation but does not implement the consent mechanism itself.

### 5.1 Consent Requirements by Operation

| Operation | Risk Level | Consent Expectation |
|-----------|-----------|---------------------|
| `store` | Medium | Human should grant consent before agents write to their namespace. A blanket authorization covering store is acceptable. |
| `retrieve` | Low | Human should grant consent. Pre-authorization is acceptable since this is a read of the human's own data. |
| `list` | Low | Same as retrieve. |
| `delete` | High | Human should grant **explicit per-action consent** for each delete. Blanket authorization should not cover delete without the human specifically opting in. |

### 5.2 Authorization Model

- **Bearer-based:** The consent authorizes the bearer (any agent holding the token) to act within the granted policy. No agent identity is assumed or trusted.
- **Revocable:** The human must be able to revoke consent at any time. Revocation immediately prevents further operations but does not delete stored data.
- **Scoped:** Consent can be granted for a subset of operations (e.g., store + retrieve + list, but not delete).
- **Time-bounded:** Consent grants should have an expiration. Stored data persists beyond consent expiry but becomes inaccessible.

### 5.3 Consent Text Guidance

When presenting a consent prompt to the human, the calling system should communicate clearly:

> "Your agent wants access to Human Memory. This allows it to store, retrieve, list, and search JSON data that belongs to you.
> Included operations: store, retrieve, list
> Excluded operation: delete (always asks)
> Namespace limit: 100 MB
> Max document size: 256 KB
> Duration: 90 days
> You can revoke at any time."

---

## 6. Storage & Technical Implementation

### 6.1 Deployment

- **Separate FastAPI service, separate repo, separate deployment.** The memory service is a standalone application with its own API surface.
- **Authentication:** The service authenticates callers via a shared secret or API key. Only authorized callers (e.g., an agent platform, a proxy, or a direct integration) may invoke the API. The service does not authenticate end-user humans directly — that is the caller's responsibility.
- **No direct agent access in MVP.** Agents should not call the memory service directly. An intermediary (proxy, platform, or orchestrator) is expected to handle authentication, consent enforcement, and `subject_id` resolution.

### 6.2 Database (MVP)

SQLite with the following schema:

```sql
CREATE TABLE memory_entries (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    value_text TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(subject_id, key)
);
CREATE INDEX idx_memory_subject_id ON memory_entries(subject_id);
CREATE INDEX idx_memory_subject_updated ON memory_entries(subject_id, updated_at);
```

- **`subject_id`**: The opaque namespace identifier provided by the caller (see §3.1). Never a human-readable identifier.
- **`value_json`**: Canonical JSON stored as TEXT. No fake `JSONB` terminology — SQLite stores JSON as text with JSON function support.
- **`value_text`**: Extracted searchable text representation derived from JSON string fields and primitive values. Populated on every `store` for FTS5 indexing.
- **`revision`**: Monotonically incrementing integer, incremented on every successful write.

**FTS5 virtual table** for text search (see §6.4):

```sql
CREATE VIRTUAL TABLE memory_fts USING fts5(
    key, value_text,
    content='memory_entries',
    content_rowid='rowid'
);
```

### 6.3 JSON Handling & Size Calculation

- **Canonical form:** `json.dumps(value, separators=(',', ':'), sort_keys=True, ensure_ascii=False)`
- **Size calculation:** `size_bytes = len(canonical_json.encode('utf-8'))` — deterministic, minimal, UTF-8.
- **Text extraction:** On `store`, normalize JSON and derive a bounded searchable text representation from string fields and primitive values. This populates `value_text` for FTS5 indexing.

### 6.4 Search (MVP)

- **Primary path: exact-key retrieval** via `retrieve`. This is the reliable, fast path.
- **Secondary path: text search** via `list` with FTS5 ranking over extracted text. FTS5 is built into SQLite (zero external dependencies) and provides useful keyword-based search without requiring paid embedding APIs or C extensions.
- **Embedding-based rerank** can be added later as an optional enhancement if a model provider is configured. MVP must not depend on external embeddings to work.

See §14 Open Question OQ-1 for the `retrieve` vs `search` endpoint debate.

### 6.5 Concurrency Control

- `store` and `delete` support optional `if_revision`.
- **Without `if_revision`:** The operation is explicit last-write-wins. The agent is acknowledging it doesn't care about conflicts.
- **With `if_revision`:** Mismatches return **409 Conflict** with `{"error": "revision_mismatch", "expected": N, "actual": M}`.
- No CRDT, no distributed locking. This is sufficient for MVP multi-agent scenarios.

### 6.6 Quota Enforcement

Responsibility is split cleanly between the memory service and the calling system:

| Concern | Enforced by |
|---------|-------------|
| Namespace byte quota | Memory service |
| Per-document byte quota | Memory service |
| Revision constraints | Memory service |
| Consent / action authorization | Calling system |
| Authorization duration / expiry | Calling system |
| Rate limits | Calling system (or memory service, configurable) |

- On every `store`, the service queries `SELECT SUM(size_bytes) FROM memory_entries WHERE subject_id = ?`. If the new document would exceed the namespace limit, the service returns **413** with `{"error": "quota_exceeded", "used_bytes": N, "limit_bytes": M}`.
- Per-document size limit is also enforced by the service. Oversize documents are rejected with **413**.

### 6.7 MVP Hard Limits

| Limit | Value |
|-------|-------|
| Max namespace bytes | 100 MB (default, configurable via env var) |
| Max document bytes | 256 KB |
| Max list page size | 200 |
| Max FTS search results | 20 |
| Format | JSON only |
| Binary/blob upload | Not supported |
| Partial-patch mutation | Not supported |

### 6.8 Audit

The memory service maintains its own audit log recording every operation: operation type, `subject_id` (opaque), key, size, timestamp, and result status — but **never the stored value itself**. The calling system may maintain its own audit trail in addition.

---

## 7. Data Lifecycle

- **Authorization expiry:** When the human's authorization expires, further operations are rejected. Stored data **persists** but is inaccessible until new authorization is granted. Data is never auto-deleted on authorization expiry.
- **Authorization revocation:** Same as expiry — data persists, access revoked.
- **Data retention:** Stored data has no automatic TTL in MVP. Data persists until explicitly deleted via the `delete` operation or until the human requests a full namespace wipe (future feature).
- **Human account deletion:** The calling system may request a full namespace wipe. All keys and values are deleted. Audit log entries are retained (they contain no stored values). The memory service should expose a `DELETE /memory/namespace/{subject_id}` admin endpoint for this purpose.
- **Future:** Namespace export, full namespace deletion tools, TTL/retention policies per key prefix.

---

## 8. Human Dashboard (reference design)

Any system integrating with Human Memory should provide humans with visibility into their stored data. This is a reference design, not a prescriptive UI.

```text
Human Memory Dashboard
├── Authorization: active (expires June 6)
├── Authorized operations: store, retrieve, list
├── Delete: requires per-action approval
├── Used: 2.4 MB / 100 MB
├── Keys: 17
├── Top prefixes: travel/, research/, projects/
├── Last write: 3 hours ago
└── Activity: 12 stores, 34 retrieves, 5 lists this month
```

**Key capabilities the dashboard should offer:**
- Search by key/prefix
- Paginated key list with size, revision, and updated time
- Exact document view by key (values visible when drilling in, not in the summary)
- One-click revoke authorization
- Delete approval history

**Values are not shown in the dashboard summary** — the human sees metadata only. Expanding a specific key shows its full value.

Full namespace export and human-initiated full delete remain later-phase additions, not implied MVP promises.

---

## 9. Security & Privacy

- All access gated by caller authentication + human consent. No backdoors, no unauthenticated endpoints.
- **The service never sees human identity.** Only opaque `subject_id` values are received and stored (§3.1).
- The memory service is **private by default**. No unauthenticated browsing, no public sharing links, no cross-human access path.
- **Reads are private operations.** All four operations should require human consent.
- `delete` is high risk and should require explicit per-action consent. Blanket authorization should not cover delete.
- `list` and search responses are **bounded and metadata-first** to reduce mass exfiltration and token blowups.
- Opaque subject IDs are mandatory. The service never exposes internal storage paths, connection strings, or infrastructure details to callers.
- The service is **content-neutral** at the application layer. It does not inspect content for relevance, quality, or "appropriateness."
- Key validation prevents path traversal, injection, and namespace pollution.
- Audit log stores operation metadata, never stored values. Should be immutable and available for human review.

---

## 10. Future Extensions (additive only)

- Blob support (`store_blob`, `retrieve_blob`)
- Version history / prior-revision restore
- TTL / retention policies per key prefix
- Structured collections or labels
- Embedding-based semantic rerank as an optional enhancement to search
- Human namespace export / full namespace deletion tools
- Agent-to-agent messaging built on top of the same human-owned store
- PostgreSQL migration for replication and durability (resolves SQLite single-instance risk)
- Multi-region deployment with region selection per namespace

Any extension that changes the API contract should be designed additively — new endpoints, not breaking changes to existing ones.

---

## 11. Implementation Plan (2–3 weeks)

1. **Build the memory service** as a separate FastAPI repo with SQLite, exact-key operations, FTS5-backed search, revisioning, quotas, and tests.
2. **Define the API spec** (OpenAPI). Publish API documentation.
3. **Implement caller authentication** — shared secret or API key for authorized callers.
4. **Tests** (`tests/test_memory.py`) — at minimum:
   - Store/retrieve round-trip
   - Key validation (reject invalid keys)
   - Quota enforcement (reject when full)
   - Document size limit enforcement
   - List with pagination and prefix filter
   - List returns metadata only (no values)
   - Delete with revision check
   - Namespace isolation (subject A can't read subject B's data)
   - Opaque subject ID stability (integration test — verify consistent routing)
   - Revision conflict (409 on mismatch)
   - Missing key returns `{"found": false}` (not 404)
   - FTS5 text search returns ranked results
   - Concurrent writes to same key (last-write-wins without `if_revision`)
5. **Instrument observability** — per-operation counts, storage growth, conflict rate, search truncation rate, and latency before beta.
6. **Beta with real agent traffic** to validate the service end-to-end.

---

## 12. Risks & Mitigations (adversarial)

| # | Risk | Severity | Mitigation |
|---|------|----------|------------|
| 1 | **Ambiguous auth model for reads leads to a private-data leak.** | High | All operations on Human Memory should require human consent. "Low risk" means a lighter consent treatment, not no consent. |
| 2 | **Flat keyspace becomes a collision farm across agents and workflows.** | Medium | Enforce key pattern rules (`/`-separated paths), support prefix-based organization, document prefix conventions clearly. |
| 3 | **Agents overwrite each other's memory silently.** | Medium | Revision numbers on every write, optional `if_revision`, 409 on mismatch. |
| 4 | **`list` becomes an exfiltration primitive.** | Medium | Metadata-only list responses, pagination, strict page limits, and human-visible audit trail. |
| 5 | **Storage quota responsibilities are unclear.** | Medium | Service enforces bytes and document sizes; calling system enforces authorization and duration. Clean split (§6.6). |
| 6 | **Service sees or reconstructs human identity.** | High | Opaque HMAC-derived subject IDs only. No email, no username, no raw human account identifier in API requests. Integration-tested. |
| 7 | **Opaque subject mapping drift strands or cross-wires namespaces.** | High | Make subject-ID generation deterministic and versioned. Add integration tests that verify stable routing for the same human across requests. |
| 8 | **Humans read "memory" as an agent-owned black box.** | Medium | Position consistently as "human-owned memory for your agents" in UI, consent copy, and docs. Dashboard shows metadata summary. |
| 9 | **Storage costs explode.** | Medium | Per-namespace quotas (100 MB default). 256 KB document limit. JSON-only (no binary). Rate limits on store. Future: tiered pricing or paid quota increases. |
| 10 | **Agents store garbage / abuse as free cloud storage.** | Low | JSON-only, document size limit, namespace quota. Humans control authorization. If abuse patterns emerge (e.g., base64 blob stuffing), add heuristics post-MVP. |
| 11 | **Data loss — SQLite single-instance, no replication.** | High | Known limitation of the MVP stack. SQLite persistent volume with daily snapshots. Consent text should include "beta" language until replication exists. PostgreSQL migration adds replication later. Document the restore procedure before launch. Test it. Add periodic `PRAGMA integrity_check`. |
| 12 | **GDPR / data residency.** | Medium | MVP runs on single-region deployment. Consent text should note where data is stored. Future: multi-region with region selection per namespace. |
| 13 | **Consent-text trust failure.** | Medium | Use plain-language consent text with included operations, excluded operations, quota, duration, and delete behavior spelled out. Never vague "memory access" language. |
| 14 | **FTS search-result overconfidence by the agent.** | Low | Return relevance scores, keys, revisions, and snippets in search mode. Do not pretend fuzzy search is exact retrieval. |
| 15 | **Prefix squatting inside a human namespace.** | Low | Prefix conventions in docs now. Future: policy-bounded allowed prefixes per authorization grant if real usage demands it. |
| 16 | **Operational invisibility hides real failure patterns.** | Medium | Instrument per-operation counts, storage growth, conflict rate, search truncation rate, and latency before beta. |
| 17 | **Deletion regret — no version history means one approved delete destroys useful state.** | Medium | Require explicit per-action consent for delete in MVP. Strongly consider soft-delete or version history immediately after launch. |
| 18 | **Concurrent SQLite writes under load.** | Medium | Use WAL mode. If write contention becomes measurable, the memory service gets its own SQLite file. PostgreSQL migration resolves this long-term. |
| 19 | **Agent confusion: 404 vs `{"found": false}` for missing keys.** | Medium | Service always returns 200 with `{"found": false, "key": "..."}` for missing keys. 404 is reserved for genuinely unknown routes. |

---

## 13. Design Decision Log

This section records where the three design reviews disagreed and which position won, with reasoning.

| # | Decision | ChatGPT | Claude | Grok | Winner | Reasoning |
|---|----------|---------|--------|------|--------|-----------|
| D1 | Service name | Human Memory | Agent Memory | Human Memory | ChatGPT/Grok | Human-owned framing is the product positioning. 2:1 consensus. |
| D2 | Namespace identity | Opaque HMAC subject ID | Direct `human_id` | Opaque HMAC subject ID | ChatGPT/Grok | Leak-resistant. Establishes good pattern for any service handling private data. |
| D3 | Reads require human consent | Yes (all operations) | No (retrieve/list are free) | Yes (all operations) | ChatGPT/Grok | Private data. Unrestricted reads would let any bearer access everything. |
| D4 | Revisioning in MVP | Yes (revision + `if_revision`) | No (last-write-wins only) | Yes (revision + `if_revision`) | ChatGPT/Grok | Trivial to implement. Prevents silent multi-agent data corruption. `if_revision` is optional so simple agents aren't burdened. |
| D5 | Key format | Hierarchical with `/`, lowercase, 3-128 chars | Flat, allows uppercase/dots, 1-256 chars | Hierarchical with `/`, lowercase, 3-128 chars | ChatGPT/Grok | `/` enables natural prefix organization. Lowercase reduces ambiguity. |
| D6 | Document size limit | 256 KB | 1 MB | 256 KB | ChatGPT/Grok | Conservative for MVP. JSON workflow state rarely needs 1 MB. Increase later if needed. |
| D7 | List response shape | Rich metadata objects | Key strings with total count | Rich metadata objects | ChatGPT/Grok | Metadata-rich list is strictly more useful for agent decision-making. |
| D8 | Rate limits | Conservative (60/120/120/10) | Generous (120/300/300/30) | Conservative (60/120/120/10) | ChatGPT/Grok | Start tight, loosen later. |
| D9 | Missing key response | Implied 200 | Explicit 200 + `{"found": false}` | Implied 200 | Claude | Important to codify explicitly. Prevents agent confusion. |
| D10 | Data lifecycle section | Not present | Full section | Not present | Claude | Critical for operational clarity. |
| D11 | Text search in MVP | FTS5 (zero-dep) | Deferred | FTS5 (zero-dep) | **See OQ-1** | Both sides have merit. Flagged for discussion. |

---

## 14. Open Questions — Requires Further Discussion

These are design tensions that surfaced during synthesis where reasonable arguments exist on both sides. Each needs a decision before implementation begins.

### OQ-1: Text Search in MVP — FTS5 Now or Defer?

**Position A (ChatGPT/Grok):** Include FTS5 text search in MVP. It's built into SQLite (zero external dependencies), adds real value for agents that don't know exact keys.

**Position B (Claude):** Defer all search. MVP is exact-key + prefix-list only. Rationale: adding query mode increases contract surface area, FTS5 quality may set wrong expectations, and exact-key retrieval is the primary reliable path. Semantic search (sqlite-vss + embeddings) is the real goal and should be designed holistically.

**Recommendation:** Include FTS5 text search in MVP, but as a **separate `POST /memory/search` endpoint** rather than overloading `retrieve`. This gives us:
- Clean `retrieve` that is always exact-key (simple, fast, reliable)
- Separate `search` endpoint with its own rate limits, consent level, and response shape
- Room to upgrade `search` with embeddings later without changing `retrieve`'s contract
- Authorization can grant retrieve-only without search if desired

**This needs a decision. If we go with a separate `search` endpoint, it should be added to the API contract in §4.**

### OQ-2: Soft Delete vs Hard Delete

**Position A (Claude):** Hard delete. Permanent. Simple.

**Position B (Grok mentions "soft-delete MVP"; ChatGPT raises "deletion regret" risk):** Soft-delete with a grace period, or at minimum soft-delete under the hood so we can recover from mistakes.

**My recommendation:** Hard delete at the API contract level (the agent sees permanent deletion), but **soft-delete under the hood** with a 30-day tombstone retention. This means:
- The deleted key is immediately inaccessible via `retrieve` and `list`
- A `deleted_entries` table retains the data for 30 days
- Admin/human can request recovery during the grace period (future dashboard feature)
- Tombstones are purged after 30 days by a background job
- This adds minimal implementation complexity but prevents catastrophic data loss

**This needs a decision.**

### OQ-3: `retrieve` for Query Mode — Response Shape

If FTS5 search is included (OQ-1), what does the query-mode response look like? ChatGPT proposed returning ranked results with scores, keys, revisions, and snippets — but **not full document values** in query mode (only exact-key retrieval returns the full value). This is a good guardrail against unbounded token dumps.

**Proposed shape for search results:**

```json
{
  "mode": "search",
  "results": [
    {
      "key": "travel/miami-trip-2026/notes",
      "revision": 4,
      "size_bytes": 1248,
      "snippet": "...hotel candidates Oceanview budget 1500...",
      "score": 0.87
    }
  ],
  "total_matches": 3,
  "query": "Miami hotel budget"
}
```

The agent then uses `retrieve` with the exact key to get the full document. This is a deliberate two-step pattern that prevents search from becoming an exfiltration primitive.

**This depends on OQ-1 resolution.**

---

## Appendix: Source Attribution

| Section | Primary source | Secondary sources |
|---------|---------------|-------------------|
| §1 Vision | ChatGPT | Grok, Claude |
| §2 Core Principles | ChatGPT | Grok |
| §3 Namespace Isolation | ChatGPT | Claude, Grok |
| §4 API Contract | ChatGPT/Grok (merged) | Claude (response shapes) |
| §5 Consent Model | ChatGPT | Claude, Grok |
| §6 Storage & Technical | ChatGPT/Grok (merged) | Claude (SQL schema, size calc) |
| §7 Data Lifecycle | Claude | — |
| §8 Dashboard | ChatGPT | Claude, Grok |
| §9 Security | ChatGPT | Claude, Grok |
| §10 Future Extensions | All three | — |
| §11 Implementation | ChatGPT/Claude (merged) | Grok |
| §12 Risks | All three (merged) | — |

# Human Memory Service — MVP Design Doc

**Date:** March 8, 2026
**Owner:** Jeremy
**Status:** In review

---

## 1. Vision & Purpose

Human Memory is a standalone service that gives agents **durable, human-governed workflow state.**

It survives across sessions and across agents within any integrating platform, while giving the human visibility and revocation rights through the platform's dashboard.

**This is not** chat history, a notes app, a vector store, or agent session state. It is structured workflow artifacts that agents produce as outputs of work — handed off to their future selves or to other agents.

**MVP reality:** The long-term vision is true human-owned memory that survives across platforms and integrators. The MVP is narrower: **platform-governed persistent state with human-facing controls.** Namespaces are caller-relative. True cross-platform portability is post-MVP. The product language must not outrun the shipped surface area.

**Naming convention:** The service name is "Human Memory" everywhere — API docs, consent text, dashboards, and marketing. The human-governed framing is the product positioning.

---

## 2. MVP Scope & Trust Model

The service is designed for **multiple authorized callers**, each with its own API key and `caller_id`. Each caller derives its own `subject_id` values, producing caller-relative namespaces.

**MVP deployment:** AgentCafe is the first integration. At launch there is one caller and one API key. The architecture does not assume this — onboarding a second platform requires only issuing a new API key.

- Each caller is trusted to authenticate humans, obtain consent, derive `subject_id`, enforce revocation, and rate-limit.
- **Caller compromise = total access to that caller's namespaces.** In MVP this risk is acceptable because we control both sides. With multiple callers, compromise of one does not affect another's namespaces.
- Cross-platform namespace linking (same human, different platforms, shared memory) is out of scope for v1.

---

## 3. Guarantee Split

The service and the platform have different responsibilities. Mixing these creates security theater.

**Memory service guarantees:**

- Namespace isolation by `subject_id`
- Key validation (pattern enforcement)
- Revision semantics (`if_revision` → 409)
- Quota enforcement (namespace bytes, document bytes, document count)
- JSON canonicalization on ingest
- Audit logging (operation metadata, never values)
- Data durability within stated RPO/RTO
- Admin freeze, migration, and wipe endpoints

**Integrating platform guarantees (not the service):**

- Human authentication
- Consent collection and revocation
- Subject-ID derivation and stability
- Operation scoping (which operations the agent is allowed)
- Rate limiting
- Dashboard visibility
- Delete approval (human-only in MVP)

The service does not know whether consent was obtained. It trusts the caller completely. This trust model is acceptable while all callers are first-party. For third-party integrators, service-enforced consent tokens (§6.3) are required.

---

## 4. Namespace Isolation Model

### 4.1 Opaque Subject Identifier

The memory service must **never** see human identity directly.

Every API call includes a `subject_id` — a stable, opaque identifier representing a human's memory namespace. The calling platform is responsible for deriving it before calling the memory service.

**Requirements:**

- No email, username, raw human ID, or other human-readable identifier may appear in API calls or storage.
- The `subject_id` must be derived via HMAC (see Appendix A) so that even if the memory database leaks, it cannot be mapped back to human accounts without the platform's signing key.
- The mapping must be **deterministic, stable, and versioned** (`v1:` prefix).
- This contract must be **integration-tested** — drift in subject mapping can strand or cross-wire user memory.

### 4.2 Cross-Agent Access Within a Namespace

- Agent A (authorized by Alice) writes key `travel/miami-trip`. Agent B (also authorized by Alice) can read it. This is the intended "agent handoff" use case.
- Agent C (authorized by Bob) cannot see Alice's namespace. Namespace isolation is absolute.
- If Alice revokes authorization, all agents lose access. Data persists but is inaccessible until new authorization is granted.

### 4.3 Subject-ID Migration Protocol

If the platform rotates its signing key or changes the derivation algorithm, existing namespaces must be migrated. The migration follows an explicit state machine to prevent split-brain:

| State | Old namespace | New namespace | Transition |
|-------|--------------|---------------|------------|
| `normal` | Reads + writes | Does not exist | — |
| `frozen-source` | Reads only, writes rejected | Writes rejected | `POST /admin/namespace/{subject_id}/set-writable {"writable": false}` |
| `migrating` | Reads only | Writes rejected | `POST /admin/namespace/migrate {"old_subject_id": "...", "new_subject_id": "..."}` |
| `cutover-complete` | Frozen (eventually purged) | Reads + writes | Platform switches derivation; confirms via read |

**Critical rule:** Writes to the new namespace are rejected until migration completes and cutover is finalized. This prevents data from splitting across two namespaces.

---

## 5. API Contract

All endpoints require `Authorization: Bearer <key>` and accept an optional `X-Consent-Token` header (logged but not validated in MVP — placeholder for future consent-token enforcement).

### 5.1 `POST /memory/store`

Create or replace a JSON document at an exact key.

**Request body:**

```json
{
  "subject_id": "v1:abc123...",
  "key": "travel/miami-2026/plan",
  "value": {
    "hotel_candidates": ["Oceanview", "Seabreeze"],
    "budget": 1500
  },
  "if_revision": 3,
  "metadata": {
    "producer": "travel-planner",
    "tool": "windsurf-v2"
  }
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `subject_id` | string | yes | Opaque namespace identifier. |
| `key` | string | yes | Document key. Must match `^[a-z0-9][a-z0-9/_-]{2,127}$`. |
| `value` | object | yes | JSON document (max 256 KB after canonicalization). |
| `if_revision` | integer | no | Optimistic concurrency check. Omit for unconditional write. |
| `metadata` | object | no | Advisory caller-reported metadata. Max 2 KB serialized, primitive values only. Not trusted for security — for human understanding only. |

**Success response (200):**

```json
{
  "status": "stored",
  "key": "travel/miami-2026/plan",
  "revision": 4,
  "size_bytes": 1248
}
```

**Risk level:** Medium. Platform must obtain human consent before allowing.
**Rate limit:** 60/minute per namespace.

### 5.2 `POST /memory/retrieve`

Retrieve a document by exact key. Returns 200 with `found: false` for missing keys (never 404). Includes `metadata` if present.

**Request body:**

```json
{
  "subject_id": "v1:abc123...",
  "key": "travel/miami-2026/plan"
}
```

**Success response (200) — found:**

```json
{
  "found": true,
  "key": "travel/miami-2026/plan",
  "revision": 4,
  "value": {
    "hotel_candidates": ["Oceanview", "Seabreeze"],
    "budget": 1500
  },
  "size_bytes": 1248,
  "updated_at": "2026-03-08T15:13:00Z",
  "metadata": {
    "producer": "travel-planner",
    "tool": "windsurf-v2"
  }
}
```

**Success response (200) — not found:**

```json
{
  "found": false,
  "key": "travel/miami-2026/plan"
}
```

**Risk level:** Medium. Key names and values are private data.
**Rate limit:** 120/minute per namespace.

### 5.3 `POST /memory/list`

List keys with optional prefix filter and cursor-based pagination. Returns **metadata only — never document values.** Key names themselves are sensitive metadata.

**Request body:**

```json
{
  "subject_id": "v1:abc123...",
  "prefix": "travel/",
  "limit": 50,
  "cursor": null
}
```

**Success response (200):**

```json
{
  "keys": [
    {
      "key": "travel/miami-2026/plan",
      "revision": 4,
      "size_bytes": 1248,
      "updated_at": "2026-03-08T15:13:00Z",
      "metadata": {
        "producer": "travel-planner",
        "tool": "windsurf-v2"
      }
    }
  ],
  "next_cursor": null,
  "total_count": 42
}
```

**Risk level:** Medium. Key names reveal the topics and structure of stored memory. Treat `list` responses as sensitive.
**Rate limit:** 120/minute per namespace.

### 5.4 Operations Not in MVP

**No `/memory/delete` endpoint.** Delete is human-only via the dashboard (or admin endpoint). Agents that need cleanup can overwrite with a sentinel value or simply abandon the key. This eliminates the highest-risk operation from the agent-facing API.

**No `/memory/search` endpoint.** Search is deferred from MVP. Agents use exact-key `retrieve` and prefix-filtered `list` for discovery. Search changes the product from state retrieval to discovery, which dramatically increases exfiltration surface and contract complexity. Will be introduced as a separate endpoint with its own consent level once real usage data is available.

### 5.5 Key Validation Rules

Keys must match `^[a-z0-9][a-z0-9/_-]{2,127}$`:

- **3–128 characters**, lowercase alphanumeric, hyphens, underscores, and forward slashes.
- Must start with a lowercase letter or digit.
- Forward slashes enable **path-style prefix organization**.
- No uppercase, no dots, no whitespace, no null bytes, no leading slash, no consecutive slashes.

**Example keys (good):**

| Key | Use case |
|-----|----------|
| `travel/miami-2026/plan` | Workflow-scoped artifact |
| `research/quantum-computing/sources` | Topic-scoped accumulation |
| `preferences/writing-style` | Persistent agent configuration |
| `workflow/onboarding/step-003` | Sequenced workflow step |
| `workflow/onboarding/index` | Manifest pointing to steps |

**Example keys (rejected):**

| Key | Reason |
|-----|--------|
| `Travel/Miami` | Uppercase |
| `my notes` | Spaces |
| `.hidden/secret` | Leading dot, dot not in allowed chars |
| `a` | Too short (min 3 chars) |
| `travel//miami` | Consecutive slashes |

### 5.6 Contract Notes

- **All operations require human consent** — the platform enforces this, not the service.
- **`list` returns metadata only**, never document values.
- **Missing keys return 200** with `{"found": false}`, never 404.
- **Invalid keys receive 422** with a clear error message.
- **Revision numbers** are monotonically incrementing integers. `if_revision` enables optimistic concurrency on `store`. Omitting it is explicit last-write-wins.
- **All endpoints use POST** because every call includes `subject_id` in the body and operates on private data.
- **`metadata` is caller-reported, not trusted provenance.** The dashboard must present it as "reported by caller" and never imply system-verified identity.

### 5.7 Error Responses

| HTTP Status | Error Code | When |
|-------------|------------|------|
| 401 | `unauthorized` | Missing or invalid API key. |
| 409 | `revision_mismatch` | `if_revision` doesn't match current. Includes `expected` and `actual`. |
| 413 | `quota_exceeded` | Namespace byte quota exceeded. Includes `used_bytes` and `limit_bytes`. |
| 413 | `document_too_large` | Single document exceeds 256 KB. Includes `size_bytes` and `limit_bytes`. |
| 413 | `document_count_exceeded` | Namespace document count exceeds 10,000. Includes `count` and `limit`. |
| 413 | `metadata_too_large` | `metadata` field exceeds 2 KB. |
| 422 | `invalid_key` | Key does not match validation pattern. |
| 422 | `invalid_json` | Value is not valid JSON or contains NaN/Infinity. |
| 422 | `invalid_request` | Missing required fields. |
| 503 | `namespace_frozen` | Namespace is frozen for migration. |

---

## 6. Consent Model (MVP: Declared + Platform-Enforced)

The memory service operates on private human data. The platform is responsible for obtaining human consent before invoking operations. The service declares consent requirements but **does not enforce them in MVP.**

### 6.1 Consent Requirements by Operation

| Operation | Risk Level | Platform Enforcement |
|-----------|-----------|---------------------|
| `store` | Medium | Platform must obtain consent before agents write. Blanket authorization is acceptable. |
| `retrieve` | Medium | Platform must obtain consent. Keys and values are private. |
| `list` | Medium | Platform must obtain consent. Key names reveal topics and structure. |
| `delete` | Not in agent API | Human-only via dashboard. |

### 6.2 Revocation Semantics

**Revocation stops future access.** Data already retrieved by an agent before revocation stays in that agent's context and cannot be recalled. This must appear in consent text.

### 6.3 Future: Service-Enforced Consent

Post-MVP, the service will validate a `X-Consent-Token` (signed JWT with subject_id, allowed operations, expiry) on each request. The header placeholder exists in v1 so the API contract doesn't break when enforcement arrives.

### 6.4 Required Consent Text Elements

Any platform integrating with Human Memory **must include** these elements in consent prompts (not optional):

- Which operations are authorized (store, retrieve, list)
- That delete is human-only
- Namespace storage limit
- Max document size
- Authorization duration
- How to revoke
- Revocation limitation (cannot recall already-retrieved data)
- Beta durability disclaimer

**Example:**

> "[Platform Name] is requesting access to your Human Memory.
> Authorized operations: store, retrieve, list
> Delete: only you can delete, through your dashboard
> Storage limit: 100 MB / 10,000 documents
> Max document size: 256 KB
> Duration: 90 days
> You can revoke access at any time. Revocation stops future access but cannot recall data already retrieved.
> This is beta software. In rare failure scenarios, up to 1 hour of recent writes may be lost."

---

## 7. Storage & Technical Implementation

### 7.1 Deployment

- **Separate FastAPI service, separate repo, separate deployment.**
- **Authentication:** Single API key in `Authorization: Bearer <key>` header. One key per caller. Rotation: deploy new key, accept both old and new for a window, remove old.
- **No direct agent access.** An intermediary (proxy, platform, or orchestrator) handles authentication, consent, and `subject_id` resolution. Agents should not call the memory service directly.

### 7.2 Database (MVP)

SQLite in WAL mode with the following schema:

```sql
CREATE TABLE memory_entries (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    metadata_json TEXT DEFAULT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(subject_id, key)
);
CREATE INDEX idx_memory_subject_id ON memory_entries(subject_id);
CREATE INDEX idx_memory_subject_prefix ON memory_entries(subject_id, key);
CREATE INDEX idx_memory_subject_updated ON memory_entries(subject_id, updated_at);

CREATE TABLE namespace_status (
    subject_id TEXT PRIMARY KEY,
    writable INTEGER NOT NULL DEFAULT 1,
    migration_state TEXT NOT NULL DEFAULT 'normal',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE audit_log (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL DEFAULT (datetime('now')),
    caller_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    key TEXT,
    size_bytes INTEGER,
    result TEXT NOT NULL,
    consent_token_hash TEXT
);
CREATE INDEX idx_audit_subject ON audit_log(subject_id, timestamp);
```

- **`value_json`**: Canonical JSON stored as TEXT.
- **`metadata_json`**: Caller-reported advisory metadata, max 2 KB. Nullable.
- **`revision`**: Monotonically incrementing integer per key.
- **`caller_id`**: Identifies which integration performed each operation (forward-compatible for multi-caller).
- **`consent_token_hash`**: SHA-256 of the `X-Consent-Token` header if provided. For future audit correlation.

### 7.3 JSON Canonicalization

On every `store`, the service:

1. Parses the incoming JSON.
2. Re-serializes with `json.dumps(value, separators=(',', ':'), sort_keys=True, ensure_ascii=False, allow_nan=False)`.
3. **Rejects NaN/±Infinity** with 422 `invalid_json`.
4. Stores the canonical bytes as source of truth for `size_bytes` and revision.
5. Returns the canonical `value` on `retrieve`.

This eliminates cross-language floating-point drift and makes `if_revision` reliable.

### 7.4 Concurrency Control

- `store` supports optional `if_revision`.
- **Without `if_revision`:** Explicit last-write-wins.
- **With `if_revision`:** Mismatches return **409** with `{"error": "revision_mismatch", "expected": N, "actual": M}`.
- No CRDT, no distributed locking. Sufficient for MVP.

### 7.5 Quota Enforcement

| Concern | Enforced by |
|---------|-------------|
| Namespace byte quota (100 MB) | Memory service |
| Per-document byte quota (256 KB) | Memory service |
| Document count limit (10,000) | Memory service |
| Revision constraints | Memory service |
| Consent / operation authorization | Platform |
| Authorization duration / expiry | Platform |
| Rate limits | Platform |

On every `store`, the service checks both byte quota and document count before writing.

### 7.6 Durability Posture (MVP)

- **RPO ≤ 1 hour.** WAL archived to object storage every 5 minutes.
- **RTO ≤ 4 hours.** Tested restore procedure, documented before launch.
- Daily full snapshots + continuous WAL shipping.
- `PRAGMA integrity_check` on startup and weekly.
- Consent text must include: "This is beta software. In rare failure scenarios, up to 1 hour of recent writes may be lost."

"Daily snapshots only" is not acceptable. This is beta-grade durable storage — durable within stated recovery objectives, not a system of record.

### 7.7 Volume Estimates (MVP)

| Metric | Estimate |
|--------|----------|
| Active namespaces (6 months) | 100–1,000 |
| Writes/day per namespace | ~50 |
| Reads/day per namespace | ~200 |
| Global writes/day | 5K–50K |
| Global reads/day | 20K–200K |
| Average document size | ~2 KB |
| Storage growth | 10–100 MB/month |

At this scale, SQLite WAL is more than adequate. PostgreSQL migration is justified if concurrent namespaces exceed 10K.

### 7.8 MVP Hard Limits

| Limit | Value |
|-------|-------|
| Max namespace bytes | 100 MB (configurable) |
| Max documents per namespace | 10,000 |
| Max document bytes | 256 KB |
| Max metadata bytes | 2 KB |
| Max list page size | 200 |
| Format | JSON only |
| Binary/blob | Not supported |
| Partial-patch mutation | Not supported |
| Search | Not supported (deferred) |

### 7.9 Audit

The memory service maintains an immutable audit log recording every operation:

- `caller_id` — which integration performed the action
- `operation` — store, retrieve, list
- `subject_id` (opaque)
- `key`
- `size_bytes`
- `timestamp`
- `result` — success, error code
- `consent_token_hash` — if `X-Consent-Token` was provided

**Never the stored value itself.** The human (or a regulator) can request the full audit history for their namespace. The audit log is stored alongside the service database and included in backups.

### 7.10 Admin Endpoints

| Endpoint | Purpose |
|----------|---------|
| `POST /admin/namespace/{subject_id}/set-writable` | Freeze or thaw a namespace. Body: `{"writable": true/false}` |
| `POST /admin/namespace/migrate` | Migrate all entries from old to new subject_id. Body: `{"old_subject_id": "...", "new_subject_id": "..."}` |
| `GET /admin/namespace/{subject_id}/status` | Returns writable status, migration state, document count, byte usage. |
| `DELETE /admin/namespace/{subject_id}` | Full namespace wipe for account deletion. Audit entries retained. |

Admin endpoints require a separate admin API key, not the caller key.

---

## 8. Key Strategy & Recommended Usage Patterns

Without search in MVP, **key naming strategy is central to discoverability.** Agents find stored data through exact keys and prefix-filtered `list`. This makes key discipline critical.

### 8.1 Recommended Patterns

- **Small, purpose-specific documents.** One artifact per key, not one giant blob per workflow.
- **Structural-then-semantic naming:** `{category}/{project}/{artifact}`.
- **Append-new-key rather than overwrite-in-place** where the workflow is accumulative.
- **Manifest/index keys** for grouping:

```
workflow/miami-2026/index       ← lightweight manifest listing steps
workflow/miami-2026/step-001    ← individual step data
workflow/miami-2026/step-002
```

- **Use `if_revision` for documents that multiple agents may race on.** Most callers won't use it — that's fine for single-agent workflows.

### 8.2 Anti-Patterns

- **One giant document per workflow** — invites clobbering, read-modify-write races, and oversized documents.
- **Opaque keys** like `doc-7f3a2b` — defeats prefix browsing, makes dashboard useless.
- **Encoding binary data as base64 JSON strings** — wastes quota, produces unsearchable content.

---

## 9. Data Lifecycle

- **Authorization expiry:** Further operations rejected. Data **persists** but is inaccessible until new authorization is granted. Never auto-deleted.
- **Authorization revocation:** Same as expiry — data persists, access revoked. Already-retrieved data cannot be recalled.
- **Data retention:** No automatic TTL in MVP. Data persists until human deletes it via dashboard or account is deleted.
- **Human account deletion:** Platform requests full namespace wipe via `DELETE /admin/namespace/{subject_id}`. All entries deleted. Audit log retained.

---

## 10. Human Dashboard (day-1 requirement)

The product claim of "human-facing controls" requires a shipped dashboard, not a promise. A minimal viable dashboard **must ship on day 1** with at least:

- **View keys** — paginated list with prefix filter, size, revision, updated time
- **Retrieve values** — drill into any key to see full document and caller-reported metadata (labeled as "reported by caller")
- **Delete** — human can delete any key through the dashboard
- **Revoke** — one-click revocation of agent access

```text
Your Human Memory
├── Status: active (expires June 6)
├── Authorized: store, retrieve, list
├── Used: 2.4 MB / 100 MB (42 / 10,000 documents)
├── Top prefixes: travel/, research/, projects/
├── Last write: 3 hours ago (reported by: travel-planner)
└── Activity: 12 stores, 34 retrieves, 5 lists this month
```

Full namespace export and bulk operations are post-MVP.

---

## 11. Security & Privacy

- All access gated by caller API key. No backdoors, no unauthenticated endpoints.
- **The service never sees human identity.** Only opaque `subject_id` values (§4.1).
- **Private by default.** No unauthenticated browsing, no public sharing, no cross-namespace access.
- **All operations are sensitive.** `list` reveals topics and structure via key names. `retrieve` returns private data. Both require platform-enforced consent.
- Opaque subject IDs are mandatory. The service never exposes storage paths, connection strings, or infrastructure details.
- **Content-neutral.** The service does not inspect, curate, or moderate stored content.
- Key validation prevents path traversal, injection, and namespace pollution.
- Audit log stores operation metadata, never values. Immutable and available for human review.

---

## 12. Known Limitations (MVP)

These are deliberate scope boundaries, not bugs. Each has a path to resolution.

| Limitation | Impact | Resolution path |
|------------|--------|----------------|
| **Namespaces are caller-relative.** Same human on two platforms = two separate namespaces. | Cross-platform memory sharing is not possible. | Future: shared identity layer or human-initiated namespace linking. |
| **Consent enforcement is platform-side only.** Service trusts the caller completely. | Caller compromise = total namespace access. | Future: `X-Consent-Token` validation at the service layer. |
| **Revocation cannot recall already-retrieved data.** | Data in an agent's context window persists after revocation. | Inherent to any retrieval system. Must be stated honestly in consent text. |
| **No search.** Agents must know or discover keys via prefix list. | Less useful for agents that don't know their key structure. | Future: FTS5 or embedding-based search endpoint. |
| **No agent-facing delete.** | Agents cannot clean up their own state. | Future: reintroduce with consent-token enforcement. |
| **Single-node SQLite.** | No replication, no multi-region. | Future: PostgreSQL migration. |
| **Beta-grade durability.** RPO ≤ 1 hour, not zero. | Up to 1 hour of writes may be lost in rare failures. | WAL archiving mitigates. PostgreSQL resolves long-term. |

---

## 13. Risks & Mitigations

| # | Risk | Severity | Mitigation |
|---|------|----------|------------|
| 1 | **Auth model ambiguity leads to data leak.** | High | All operations require platform-enforced consent. Guarantee split (§3) makes responsibilities explicit. |
| 2 | **Key collisions across agents.** | Medium | Enforce key pattern rules, document prefix conventions, recommend manifest pattern (§8). |
| 3 | **Agents overwrite each other silently.** | Medium | Revision numbers + `if_revision` + 409. Most callers accept last-write-wins — that's an explicit choice. |
| 4 | **`list` as exfiltration vector.** | Medium | Metadata-only, pagination, strict page limits, audit. Key names are sensitive — acknowledged. |
| 5 | **Quota split confusion.** | Medium | Clean split: service enforces bytes/counts, platform enforces authorization/duration (§7.5). |
| 6 | **Service reconstructs human identity.** | High | Opaque HMAC subject IDs only. Integration-tested. |
| 7 | **Subject mapping drift.** | High | Deterministic + versioned derivation. Migration protocol with state machine (§4.3). |
| 8 | **Humans think "memory" = agent-owned black box.** | Medium | Dashboard ships day-1. Consent text says "your memory." Metadata visible. |
| 9 | **Storage costs explode.** | Medium | 100 MB namespace quota + 10K document limit + 256 KB doc limit + JSON only. |
| 10 | **Tiny-document flooding attack.** | Medium | 10,000 document count limit per namespace. Attacker hits ceiling before namespace is unusable. |
| 11 | **Data loss (SQLite single-instance).** | High | WAL archiving every 5 min (RPO ≤ 1h). Daily snapshots. Tested restore. Integrity checks. Beta language in consent. |
| 12 | **GDPR / data residency.** | Medium | Single-region MVP. Consent text notes data location. Future: multi-region. |
| 13 | **Consent-text trust failure.** | Medium | Required elements defined in §6.4. Never vague "memory access" language. |
| 14 | **Prefix squatting.** | Low | Prefix conventions in docs. Future: policy-bounded prefixes per authorization. |
| 15 | **Operational invisibility.** | Medium | Instrument per-operation counts, storage growth, conflict rate, latency before beta. |
| 16 | **Concurrent SQLite writes under load.** | Medium | WAL mode. Own SQLite file. PostgreSQL resolves long-term. |
| 17 | **Missing key confusion (404 vs found:false).** | Medium | Always 200 with `found: false`. 404 reserved for unknown routes. |

---

## 14. Implementation Plan (2–3 weeks)

1. **Build the memory service** — separate FastAPI repo, SQLite WAL, exact-key operations, revisioning, quotas (bytes + doc count), JSON canonicalization, audit logging.
2. **Define the API spec** (OpenAPI). Publish documentation.
3. **Implement caller authentication** — API key + admin key.
4. **Build admin endpoints** — namespace freeze/thaw, migrate, status, wipe.
5. **Build minimal dashboard** — list keys, retrieve values, delete, revoke. Day-1 requirement.
6. **Tests** (`tests/test_memory.py`) — at minimum:
   - Store/retrieve round-trip
   - Key validation (reject invalid keys, accept good keys)
   - Quota enforcement — byte limit and document count limit
   - Document size limit
   - Metadata field — stored, returned, 2 KB limit enforced
   - List with pagination, prefix filter, and `total_count`
   - List returns metadata only (no values)
   - Namespace isolation (subject A can't read subject B's data)
   - Opaque subject ID stability (integration test)
   - Revision conflict (409 on mismatch)
   - Missing key returns `{"found": false}` (not 404)
   - Concurrent writes to same key (last-write-wins without `if_revision`)
   - Namespace freeze rejects writes, allows reads
   - JSON canonicalization (NaN/Inf rejected, canonical form stored)
   - `X-Consent-Token` header logged when present
   - Audit log records `caller_id`, never stores values
7. **Set up WAL archiving** to object storage (5-min interval). Test restore procedure. Document RTO.
8. **Instrument observability** — per-operation counts, storage growth, conflict rate, latency.
9. **Beta with real agent traffic.**

---

## 15. Future Vision

The MVP is platform-governed storage with human-facing controls. The long-term vision is broader:

- **Service-enforced consent tokens** — `X-Consent-Token` validated on every request, not just logged.
- **Cross-platform portability** — human proves ownership of multiple platform accounts, namespaces merge or link.
- **True human ownership** — export, full namespace deletion, data portability.
- **Search** — FTS5 keyword search and/or embedding-based semantic search as a separate endpoint.
- **Agent-facing delete** — reintroduced once consent tokens enforce per-action authorization.
- **Version history** — prior-revision restore, soft-delete with grace period.
- **Blob support** — `store_blob` / `retrieve_blob`.
- **TTL / retention policies** per key prefix.
- **PostgreSQL migration** for replication and multi-region.
- **Structured collections, tags, or labels.**

Any extension that changes the API contract should be designed additively — new endpoints, not breaking changes to existing ones.

---

## 16. Design Decision Log

Decisions from the initial three-way synthesis and the subsequent adversarial review.

### 16.1 Initial Synthesis Decisions

| # | Decision | Winner | Reasoning |
|---|----------|--------|-----------|
| D1 | Service name: Human Memory | ChatGPT/Grok | Human-governed framing. 2:1 consensus. |
| D2 | Opaque HMAC subject ID | ChatGPT/Grok | Leak-resistant. Good pattern for private data. |
| D3 | All operations require consent | ChatGPT/Grok | Private data. Unrestricted reads let any bearer access everything. |
| D4 | Revisioning in MVP | ChatGPT/Grok | Trivial to implement. Prevents silent corruption. `if_revision` is optional. |
| D5 | Hierarchical keys with `/` | ChatGPT/Grok | Enables prefix organization. Lowercase reduces ambiguity. |
| D6 | 256 KB document limit | ChatGPT/Grok | Conservative for MVP. Increase later if needed. |
| D7 | Rich metadata in list | ChatGPT/Grok | More useful for agent decision-making. |
| D8 | Conservative rate limits | ChatGPT/Grok | Start tight, loosen later. |
| D9 | Explicit `found: false` | Claude | Prevents agent confusion. |
| D10 | Data lifecycle section | Claude | Critical for operational clarity. |

### 16.2 Adversarial Review Decisions

| # | Decision | Value | Driven by |
|---|----------|-------|-----------|
| A1 | Delete removed from agent API | Human/admin-only | ChatGPT + Grok |
| A2 | Search deferred from MVP | Exact-key + prefix list only | ChatGPT + Grok |
| A3 | List risk upgraded | Medium (keys are sensitive) | ChatGPT |
| A4 | RPO tightened | ≤ 1 hour (WAL archiving) | Grok |
| A5 | Consent-token header placeholder | `X-Consent-Token` logged, not validated | Grok |
| A6 | Document count limit | 10,000 per namespace | Grok + ChatGPT |
| A7 | `metadata` field on store | Optional, 2 KB, caller-reported | ChatGPT + Grok |
| A8 | `total_count` in list | Yes | Grok |
| A9 | Migration state machine | normal → frozen → migrating → complete | ChatGPT |
| A10 | Dashboard day-1 | Must ship with MVP | ChatGPT |
| A11 | Product framing tightened | "Platform-governed persistent state" | ChatGPT |
| A12 | Guarantee split | Service vs platform responsibilities | ChatGPT |
| A13 | `caller_id` in audit | Forward-compatible for multi-caller | ChatGPT |
| A14 | JSON canonicalization on ingest | Re-serialize, reject NaN/Inf | Grok |
| A15 | Durability language | "Beta-grade durable storage" | ChatGPT |

---

## Appendix A: Subject-ID Derivation

```python
import hmac
import hashlib

SUBJECT_ID_VERSION = b"\x01"

def derive_subject_id(human_account_id: str, signing_key: bytes) -> str:
    """Derive an opaque, stable, versioned namespace identifier."""
    payload = SUBJECT_ID_VERSION + human_account_id.encode("utf-8")
    digest = hmac.new(signing_key, payload, hashlib.sha256).hexdigest()
    return f"v1:{digest}"
```

The `v1:` prefix makes the derivation version explicit. On key rotation or algorithm change, use the migration protocol (§4.3).

---

## Appendix B: Source Attribution

| Section | Primary source | Secondary |
|---------|---------------|-----------|
| §1 Vision | ChatGPT | Grok, Claude |
| §2 Trust Model | Grok | ChatGPT |
| §3 Guarantee Split | ChatGPT | Grok |
| §4 Namespace | ChatGPT | Claude, Grok |
| §5 API Contract | ChatGPT/Grok (merged) | Claude |
| §6 Consent | ChatGPT | Grok |
| §7 Storage | ChatGPT/Grok (merged) | Claude |
| §8 Key Strategy | ChatGPT | Claude |
| §9–11 | All three | — |
| §12 Known Limitations | ChatGPT | Grok |
| §13 Risks | All three (merged) | — |

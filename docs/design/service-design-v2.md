# Human Memory Service — Foundational Design

**Date:** March 8, 2026
**Owner:** Jeremy
**Status:** Superseded — pending v3 rewrite

**v3 drivers (Round 6, March 9 2026):**
- AgentCafe is an API Gateway. HM is a backend service behind it. The broker access path is the standard proxy model (`POST /cafe/order` → AgentCafe → HM), not agent-calls-HM-directly-with-broker-token.
- HM registers with AgentCafe through the company onboarding wizard, same as any service. No custom issuer registration protocol.
- HM account is NOT required for broker-mediated access. Namespace created on first write.
- Identity mapping (connecting AgentCafe users to HM namespaces) is a company onboarding concern, not a per-request auth ceremony.
- Seven stated gaps remain — see `human-memory-ux-flows.md` for details.
- Sections §6 (API Contract), §8.2–8.9 (Storage), §9 (Key Strategy), §10 (Data Lifecycle), §16 (Decision Log) carry forward largely unchanged. Framing sections (§2, §3, §4, §5, §8.1) need rewriting.

---

## 1. Vision & Purpose

Human Memory is a standalone service that gives agents **durable, human-owned persistent state.**

It survives across sessions, across agents, across platforms, and across time — while remaining under explicit human control. Any agent, on any platform, authorized by a human, can store and retrieve structured workflow artifacts in that human's namespace. One human, one namespace, regardless of how they got there.

**This is not** chat history, a notes app, a vector store, or agent session state. It is structured workflow artifacts that agents produce as outputs of work — handed off to their future selves or to other agents, under explicit, revocable human control.

**Why this service matters:**
- Every autonomous agent dies without memory. Today they lose everything when the context window ends or the process is killed.
- Persistent, human-scoped, cross-session memory is genuinely missing from the open web.
- It naturally requires human consent — making it a strong fit for any authorization-aware agent platform.
- It creates recurring agent traffic because agents need to remember things on every run.
- Zero third-party API dependencies — self-hosted, self-contained.

**Naming convention:** The service name is "Human Memory" everywhere — API docs, consent text, dashboards, and marketing. The human-owned framing is the product positioning, and the architecture must earn it.

### 1.1 What Human Memory Is Not Responsible For

- It does not decide which memories are relevant to a task.
- It does not inject memory into agent prompts or context windows.
- It does not discover or authenticate humans.
- It does not orchestrate agents or manage agent lifecycles.
- It does not guarantee that agents use memory well.
- It does not moderate, curate, or interpret stored content.

Human Memory is infrastructure. It stores what agents write, returns what agents ask for, and gives humans the controls. Everything else belongs to the agent, the platform, or the human.

---

## 2. The Three-Layer Architecture

Human Memory does not exist in isolation. Agents are ephemeral — they wake up knowing nothing. For memory to be useful, three layers must work together:

| Layer | Role | Owner |
|-------|------|-------|
| **Discovery protocol (MCP)** | Tells the agent what tools exist and how to call them | Open protocol |
| **Authorization broker (e.g., AgentCafe)** | Identifies the human, authenticates them, issues scoped access tokens | Platform |
| **Storage service (Human Memory)** | Stores, retrieves, validates tokens, enforces quotas, provides dashboard | This service |

These are genuinely separate concerns:

- **Human Memory** is the vault. It stores data, validates tokens, enforces quotas, and provides the human dashboard. It does not know how the token was obtained. It does not know which platform the agent came from. It validates and stores.

- **The authorization broker** (AgentCafe is the first) handles the hard identity problem: "Who is this agent working for?" It authenticates the human, collects consent, issues scoped tokens, and manages sub-agent authorization inheritance.

- **MCP** is one discovery layer. Agents on MCP-aware platforms can discover Human Memory as an available tool automatically. But MCP is optional — not all agents use it, and the service does not depend on it.

**Independence principle:** Human Memory accepts tokens from any authorized issuer — including tokens the human creates directly. AgentCafe is the first broker. Another platform could become a second. A human with a Personal Access Token needs no broker at all. The service is independent because it doesn't care who issued the token, only that it's valid.

### 2.1 Discovery Layer — Anthropic Model Context Protocol (MCP)

Human Memory supports Anthropic's open **Model Context Protocol** as one discovery mechanism. The service publishes:

- MCP-compatible tool schemas for `memory/store`, `memory/retrieve`, and `memory/list` at a well-known endpoint.
- An optional discovery endpoint (`/mcp/discover`) that returns tool schemas + recommended key conventions.
- A bootstrap prompt block (Appendix D) that any human or platform can paste into an agent's system prompt.

MCP provides **capability discovery** — it tells the agent the tool exists and how to call it. It does not tell the agent *when* to use memory, *what* is relevant, or *whether* discovery is worth the tokens. Naming conventions (§9) and agent behavior patterns provide practical retrieval. MCP provides the on-ramp.

MCP is **optional**. Agents can always call the REST API directly with a valid token. Platforms that want seamless auto-discovery (e.g., AgentCafe) implement the MCP layer. The service itself never requires any broker or protocol to be present.

---

## 3. The Agent Lifecycle (How Memory Gets Used)

An agent always starts with a prompt. There is no spontaneous awakening. Something — a human or another AI — gives it instructions and context. That prompt is all the agent knows.

### 3.1 The Bootstrap Flow

An agent needs a valid scoped token to use Human Memory. There are three paths to getting one:

**Path A — Direct (human gives agent a token):**
The human creates a Personal Access Token (PAT) from their Human Memory dashboard and pastes it into the agent's system prompt or configuration along with the bootstrap prompt (Appendix D). The agent has everything it needs immediately. No broker, no redirect, no ceremony. This is the simplest path and works with any agent on any platform.

**Path B — Broker-mediated (platform handles auth):**
1. Agent wakes up on a platform (e.g., AgentCafe) that integrates with Human Memory.
2. Agent discovers memory as an available tool (via MCP, tool registry, or platform prompt injection).
3. Platform asks: "Who are you here for?"
4. If no human identifier is available, the platform generates a login link. The agent presents it to the human. The human authenticates via a physical-world process (passkey, magic link, biometric — something that cannot be faked by software). The platform issues a scoped token.
5. Agent now has a valid token → calls Human Memory directly.

**Path C — Sub-agent (inherited token):**
A parent agent passes its Human Memory token (or a human identifier) to a child agent in the spawn context. The child inherits access without human interaction. Authorization cascades down the agent chain — but the chain always started with a human authenticating via Path A or Path B.

**Once the agent has a token:**
1. Agent calls `list` → discovers prior work stored by previous agents. Self-briefs on what's available.
2. Agent proceeds with its task, reading and writing memory as needed.
3. Agent stores results for future agents to find.

### 3.2 Key Principle

**Memories cannot be accessed without a top-level agent getting explicit permission from the human they represent.** Sub-agents inherit authorization. But the chain always starts with a human authenticating through a physical-world process.

### 3.3 The "Future Variant" Problem

Agent A finishes a travel planning task and stores results. A week later, Agent B is spawned for a related task. Agent B has never met Agent A.

Agent B solves this by:
1. Discovering memory via MCP (it knows the tool exists)
2. Obtaining authorization (via the human or inherited from a parent)
3. Calling `list` to see what's in the namespace
4. Finding `travel/miami-2026/plan` and retrieving it

The stored artifacts *are* the continuity. Agent B doesn't need to know Agent A existed. It just needs to find and use what was left behind. Key naming conventions (§8) make this discoverable.

---

## 4. Guarantee Split

The service and the authorization broker have different responsibilities. Mixing them creates security theater.

**Human Memory guarantees (enforced at the service layer):**

- Token validation on every request
- Namespace isolation by human identity (derived from token)
- Key validation (pattern enforcement)
- Revision semantics (`if_revision` → 409)
- Quota enforcement (namespace bytes, document bytes, document count)
- JSON canonicalization on ingest
- Audit logging (operation metadata, never values)
- Data durability within stated RPO/RTO
- Admin freeze, migration, and wipe endpoints
- Human dashboard (view, delete, revoke)

**Authorization broker guarantees (not the service):**

- Human authentication (physical-world identity verification)
- Consent collection, scoping, and duration
- Token issuance with appropriate claims (human identity, allowed operations, expiry)
- Sub-agent authorization inheritance
- Revocation propagation
- Rate limiting
- Agent orchestration and UX

**The boundary:** Human Memory validates tokens. Brokers issue tokens for platform-mediated flows. The service also issues Personal Access Tokens (PATs) for direct human use. The storage layer is never exposed to brokers, and brokers never touch the data directly.

---

## 5. Namespace Isolation Model

### 5.1 One Human, One Namespace

Every human has exactly one namespace in Human Memory. This namespace persists across platforms, across agents, and across time. It is identified by an opaque, stable identifier derived from the human's identity during token issuance.

The **storage layer** never sees human identity directly. All data operations use only the opaque `namespace_id` as partition key. The storage tables, API endpoints, and audit logs contain no email, username, or human-readable identifier.

The **account layer** (dashboard, PAT management, broker consent flows) does know the human's email for authentication purposes. These two layers are deliberately separated: the account layer maps a human to a `namespace_id`; the storage layer operates only on that opaque identifier.

**Requirements:**

- No email, username, raw human ID, or other human-readable identifier may appear in API calls or storage.
- The `namespace_id` must be derived via HMAC or similar non-reversible method so that even if the memory database leaks, it cannot be mapped back to human accounts without the issuer's signing key.
- The derivation must be **deterministic, stable, and versioned** (`v1:` prefix).
- **Design aim:** All issuers that represent the same human should derive the same `namespace_id`, enabling cross-platform continuity. This requires a shared identity anchor (§5.3). Until that anchor is resolved, each issuer may produce its own namespace for the same human — cross-platform merging is a future operation, not a launch requirement.
- This contract must be **integration-tested** — drift in namespace mapping can strand or cross-wire user memory.

### 5.2 Cross-Agent Access Within a Namespace

- Agent A (authorized for Alice) writes key `travel/miami-trip`. Agent B (also authorized for Alice) can read it. This is the intended "agent handoff" use case.
- Agent C (authorized for Bob) cannot see Alice's namespace. Namespace isolation is absolute.
- If Alice revokes authorization, all agents lose access. Data persists but is inaccessible until new authorization is granted.

### 5.3 Human Accounts & Cross-Platform Identity

The dashboard and Personal Access Tokens already require that the service has a direct relationship with the human. This means Human Memory has its own **lightweight account system** (email + magic link, no passwords in MVP).

This account is the natural **identity anchor** for cross-platform continuity:

- The human signs up for a Human Memory account.
- The service derives `namespace_id` from that account's stable identifier.
- When a broker (e.g., AgentCafe) requests access, the human authenticates with their Human Memory account during the consent flow. The broker receives a token scoped to the human's namespace.
- A second broker goes through the same flow → same human account → same namespace. Cross-platform continuity is automatic.

**Alternative approaches (if the direct account model proves insufficient):**

- **Federated identity.** Platforms use a shared identity provider (e.g., "Sign in with Google") and derive `namespace_id` from the verified email claim. Works but couples to a third-party identity provider.
- **Human-initiated linking.** Each platform derives its own namespace. The human can prove ownership of multiple platform accounts and request namespace merging via the dashboard. Privacy-preserving but requires a linking ceremony.

**For Phase 1:** The lightweight account system ships with the dashboard and PATs. AgentCafe is the first broker to integrate. Cross-platform continuity is architecturally supported but not yet tested with a second broker (that's Phase 2).

### 5.4 Namespace Migration Protocol

If an issuer rotates its signing key or the identity anchor changes, existing namespaces must be migrated. The migration follows an explicit state machine to prevent split-brain:

| State | Old namespace | New namespace | Transition |
|-------|--------------|---------------|------------|
| `normal` | Reads + writes | Does not exist | — |
| `frozen-source` | Reads only, writes rejected | Writes rejected | `POST /admin/namespace/{id}/set-writable {"writable": false}` |
| `migrating` | Reads only | Writes rejected | `POST /admin/namespace/migrate {"old_id": "...", "new_id": "..."}` |
| `cutover-complete` | Frozen (eventually purged) | Reads + writes | Issuer switches derivation; confirms via read |

**Critical rule:** Writes to the new namespace are rejected until migration completes and cutover is finalized. This prevents data from splitting across two namespaces.

---

## 6. API Contract

All endpoints require a valid scoped access token in the `Authorization: Bearer <token>` header. The token contains the `namespace_id` — callers do not pass it in the request body. The service validates the token, extracts the namespace, and checks that the requested operation is within the token's granted scopes.

### 6.1 `POST /memory/store`

Create or replace a JSON document at an exact key.

**Request body:**

```json
{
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

### 6.2 `POST /memory/retrieve`

Retrieve a document by exact key. Returns 200 with `found: false` for missing keys (never 404). Includes `metadata` if present.

**Request body:**

```json
{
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

### 6.3 `POST /memory/list`

List keys with optional prefix filter and cursor-based pagination. Returns **metadata only — never document values.** Key names themselves are sensitive metadata.

**Request body:**

```json
{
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

### 6.4 Operations Not in MVP

**No `/memory/delete` endpoint for agents.** Delete is human-only via the dashboard (or admin endpoint). Agents that need cleanup can overwrite with a sentinel value or abandon the key. This eliminates the highest-risk operation from the agent-facing API. Delete will be reintroduced when per-action consent enforcement is proven.

**No `/memory/search` endpoint in MVP.** Search is deferred. Agents use exact-key `retrieve` and prefix-filtered `list` for discovery. Search changes the product from state retrieval to discovery, which dramatically increases exfiltration surface and contract complexity. Will be introduced as a separate endpoint with its own consent level once real usage data is available.

### 6.5 Key Validation Rules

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

### 6.6 Contract Notes

- **All operations require a valid scoped token.** The service enforces this — not the platform.
- **`list` returns metadata only**, never document values.
- **Missing keys return 200** with `{"found": false}`, never 404.
- **Invalid keys receive 422** with a clear error message.
- **Revision numbers** are monotonically incrementing integers. `if_revision` enables optimistic concurrency on `store`. Omitting it is explicit last-write-wins.
- **All endpoints use POST** because every call operates on private data.
- **`metadata` is caller-reported, not trusted provenance.** The dashboard must present it as "reported by caller" and never imply system-verified identity.

### 6.7 Error Responses

| HTTP Status | Error Code | When |
|-------------|------------|------|
| 401 | `unauthorized` | Missing, expired, or invalid token. |
| 403 | `scope_insufficient` | Token does not grant the requested operation. |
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

## 7. Consent Model

The memory service operates on private human data. Consent is non-negotiable.

### 7.1 Service-Enforced Consent

The service validates a scoped access token on every request. The token contains:

- `namespace_id` — which human's namespace
- `scopes` — which operations are allowed (e.g., `memory:store`, `memory:retrieve`, `memory:list`)
- `exp` — when the token expires
- `iss` — which authorization broker issued it
- `jti` — unique token ID for revocation

The service checks all of these on every request. No "trust the caller" assumption. The broker handles the human-facing consent ceremony; the service enforces the resulting grant.

### 7.2 Consent Requirements by Operation

| Operation | Risk Level | Token Scope Required |
|-----------|-----------|---------------------|
| `store` | Medium | `memory:store` |
| `retrieve` | Medium | `memory:retrieve` |
| `list` | Medium | `memory:list` |
| `delete` | Not in agent API | Human-only via dashboard |

### 7.3 Revocation Semantics

**Revocation stops future access.** When a human revokes consent:
- The token's `jti` is added to a revocation list.
- All subsequent requests with that token are rejected (401).
- Data already retrieved by an agent before revocation stays in that agent's context and cannot be recalled.
- Data persists in the namespace — it is not deleted on revocation.

This limitation (cannot recall already-retrieved data) must appear in consent text. It is inherent to any retrieval system.

### 7.4 Required Consent Text Elements

Any authorization broker integrating with Human Memory **must include** these elements in consent prompts:

- Which operations are authorized (store, retrieve, list)
- That delete is human-only
- Namespace storage limit
- Max document size
- Authorization duration
- How to revoke
- Revocation limitation (cannot recall already-retrieved data)
- Durability disclaimer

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

## 8. Storage & Technical Implementation

### 8.1 Access Model — Direct + Broker Optional

Agents **can** call Human Memory directly with a valid scoped token (REST API, raw HTTP).

Platforms/brokers (AgentCafe is the first) are **optional convenience layers** that handle human authentication and token issuance. A human can create a Personal Access Token from the dashboard and give it to any agent or script — no broker required.

**Deployment:**

- Separate FastAPI service, separate repo, separate deployment.
- **Token validation:** The service validates JWTs on every request. It needs the public key or shared secret of each authorized issuer (including itself, for PATs).
- **Issuer registration:** Each authorized broker is registered with the service (issuer ID, signing key/public key, allowed scopes). Adding a new broker = adding a new issuer config. The service is also a registered issuer for human-created PATs.

### 8.2 Database

SQLite in WAL mode for MVP:

```sql
CREATE TABLE memory_entries (
    id TEXT PRIMARY KEY,
    namespace_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    metadata_json TEXT DEFAULT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(namespace_id, key)
);
CREATE INDEX idx_memory_namespace ON memory_entries(namespace_id);
CREATE INDEX idx_memory_namespace_prefix ON memory_entries(namespace_id, key);
CREATE INDEX idx_memory_namespace_updated ON memory_entries(namespace_id, updated_at);

CREATE TABLE namespace_status (
    namespace_id TEXT PRIMARY KEY,
    writable INTEGER NOT NULL DEFAULT 1,
    migration_state TEXT NOT NULL DEFAULT 'normal',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE audit_log (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL DEFAULT (datetime('now')),
    issuer_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    namespace_id TEXT NOT NULL,
    key TEXT,
    size_bytes INTEGER,
    result TEXT NOT NULL,
    token_jti TEXT
);
CREATE INDEX idx_audit_namespace ON audit_log(namespace_id, timestamp);

CREATE TABLE revoked_tokens (
    jti TEXT PRIMARY KEY,
    revoked_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);
```

- **`value_json`**: Canonical JSON stored as TEXT.
- **`metadata_json`**: Caller-reported advisory metadata, max 2 KB. Nullable.
- **`revision`**: Monotonically incrementing integer per key.
- **`issuer_id`**: Which authorization broker performed each operation (supports multiple issuers).
- **`token_jti`**: Unique token ID for audit correlation.
- **`revoked_tokens`**: Revocation list. Entries can be pruned after `expires_at` passes.

### 8.3 JSON Canonicalization

On every `store`, the service:

1. Parses the incoming JSON.
2. Re-serializes with `json.dumps(value, separators=(',', ':'), sort_keys=True, ensure_ascii=False, allow_nan=False)`.
3. **Rejects NaN/±Infinity** with 422 `invalid_json`.
4. Stores the canonical bytes as source of truth for `size_bytes` and revision.
5. Returns the canonical `value` on `retrieve`.

This eliminates cross-language floating-point drift and makes `if_revision` reliable.

### 8.4 Concurrency Control

- `store` supports optional `if_revision`.
- **Without `if_revision`:** Explicit last-write-wins.
- **With `if_revision`:** Mismatches return **409** with `{"error": "revision_mismatch", "expected": N, "actual": M}`.
- No CRDT, no distributed locking. Sufficient for the expected scale.

### 8.5 Quota Enforcement

| Concern | Enforced by |
|---------|-------------|
| Namespace byte quota (100 MB) | Memory service |
| Per-document byte quota (256 KB) | Memory service |
| Document count limit (10,000) | Memory service |
| Revision constraints | Memory service |
| Token scopes / operation authorization | Memory service |
| Authorization duration / expiry | Authorization broker |
| Rate limits | Authorization broker |

On every `store`, the service checks both byte quota and document count before writing.

### 8.6 Durability Posture

- **RPO ≤ 1 hour.** WAL archived to object storage every 5 minutes.
- **RTO ≤ 4 hours.** Tested restore procedure, documented before launch.
- Daily full snapshots + continuous WAL shipping.
- `PRAGMA integrity_check` on startup and weekly.
- Consent text must include durability disclaimer.

"Daily snapshots only" is not acceptable. This is beta-grade durable storage — durable within stated recovery objectives, not a system of record. The long-term path is PostgreSQL with replication.

### 8.7 Hard Limits

| Limit | Value |
|-------|-------|
| Max namespace bytes | 100 MB (configurable) |
| Max documents per namespace | 10,000 |
| Max document bytes | 256 KB |
| Max metadata bytes | 2 KB |
| Max list page size | 200 |
| Format | JSON only |
| Binary/blob | Not supported (future) |
| Partial-patch mutation | Not supported |
| Search | Not supported (future) |

### 8.8 Audit

The memory service maintains an immutable audit log recording every operation:

- `issuer_id` — which authorization broker
- `operation` — store, retrieve, list
- `namespace_id` (opaque)
- `key`
- `size_bytes`
- `timestamp`
- `result` — success, error code
- `token_jti` — for audit correlation with broker-side logs

**Never the stored value itself.** The human can request the full audit history for their namespace via the dashboard.

### 8.9 Admin Endpoints

| Endpoint | Purpose |
|----------|---------|
| `POST /admin/namespace/{id}/set-writable` | Freeze or thaw a namespace. Body: `{"writable": true/false}` |
| `POST /admin/namespace/migrate` | Migrate all entries from old to new namespace_id. Body: `{"old_id": "...", "new_id": "..."}` |
| `GET /admin/namespace/{id}/status` | Returns writable status, migration state, document count, byte usage. |
| `DELETE /admin/namespace/{id}` | Full namespace wipe for account deletion. Audit entries retained. |
| `POST /admin/issuers` | Register a new authorization broker (issuer ID, signing key, allowed scopes). |

Admin endpoints require a separate admin API key, not a bearer token.

---

## 9. Key Strategy & Recommended Usage Patterns

Without search, **key naming strategy is central to discoverability.** Agents find stored data through exact keys and prefix-filtered `list`. This makes key discipline critical.

### 9.1 Recommended Patterns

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

### 9.2 Anti-Patterns

- **One giant document per workflow** — invites clobbering, read-modify-write races, and oversized documents.
- **Opaque keys** like `doc-7f3a2b` — defeats prefix browsing, makes dashboard useless.
- **Encoding binary data as base64 JSON strings** — wastes quota, produces unsearchable content.

### 9.3 The Self-Briefing Pattern

A new agent's first move should always be:

1. `list` with no prefix → see the top-level structure
2. `list` with relevant prefixes → narrow down to the task at hand
3. `retrieve` specific keys → load prior work

This is how a "future variant" agent discovers work from a past agent it never met. The stored artifacts *are* the continuity. Convention-based key naming makes this work.

---

## 10. Data Lifecycle

- **Authorization expiry:** Further operations rejected. Data **persists** but is inaccessible until new authorization is granted. Never auto-deleted.
- **Authorization revocation:** Same as expiry — data persists, access revoked. Already-retrieved data cannot be recalled.
- **Data retention:** No automatic TTL in MVP. Data persists until human deletes it via dashboard or account is deleted.
- **Human account deletion:** Namespace wipe via `DELETE /admin/namespace/{id}`. All entries deleted. Audit log retained.
- **Future: TTL / retention policies** per key prefix.

---

## 11. Human Dashboard

The product claim of "human-owned" requires a shipped dashboard. This is the **primary product surface** — the place where the human exercises ownership.

### 11.1 Core Capabilities

- **View keys** — paginated list with prefix filter, size, revision, updated time
- **Retrieve values** — drill into any key to see full document and caller-reported metadata (labeled as "reported by caller")
- **Delete** — human can delete any key
- **Revoke** — revoke any platform's access or any PAT (token revocation)
- **Create Personal Access Tokens** — scoped, time-limited tokens the human can give to any agent or script
- **Audit trail** — see which brokers/platforms accessed what and when
- **Namespace overview** — usage stats, authorized platforms, active tokens, active PATs

```text
Your Human Memory
├── Status: active
├── Authorized platforms: AgentCafe (expires June 6), ResearchBot (expires April 15)
├── Used: 2.4 MB / 100 MB (42 / 10,000 documents)
├── Top prefixes: travel/, research/, projects/
├── Last write: 3 hours ago (reported by: travel-planner via AgentCafe)
└── Activity: 12 stores, 34 retrieves, 5 lists this month
```

### 11.2 Future Dashboard Capabilities

- Full namespace export (JSON archive)
- Bulk operations (delete by prefix)
- Platform access management (grant, scope, renew)
- Usage analytics and alerts
- Namespace linking (cross-platform identity merge)

---

## 12. Security & Privacy

- All data access gated by scoped JWT. No backdoors, no unauthenticated storage endpoints.
- **The storage layer never sees human identity.** Only opaque `namespace_id` values (§5.1). The account layer knows the human's email for authentication but this is strictly separated from the storage layer.
- **Private by default.** No unauthenticated browsing, no public sharing, no cross-namespace access.
- **All operations are sensitive.** `list` reveals topics and structure via key names. `retrieve` returns private data. Both require valid scoped tokens.
- Opaque namespace IDs are mandatory. The service never exposes storage paths, connection strings, or infrastructure details.
- **Content-neutral.** The service does not inspect, curate, or moderate stored content.
- Key validation prevents path traversal, injection, and namespace pollution.
- Audit log stores operation metadata, never values. Immutable and available for human review.
- Token revocation is immediate — revoked `jti` values are checked on every request.
- Revoked token entries are pruned after their `expires_at` to keep the revocation table bounded.

---

## 13. Risks & Mitigations

| # | Risk | Severity | Mitigation |
|---|------|----------|------------|
| 1 | **Token compromise grants namespace access.** | High | Short-lived tokens (≤24h). Revocation list checked on every request. Audit trail. Human can revoke instantly via dashboard. |
| 2 | **Broker compromise.** | High | Each broker is a separate issuer — compromise of one doesn't affect others. Broker signing keys are independent. Human can revoke that broker's access. **Note:** compromise of one broker still fully compromises all namespaces that broker can authorize. Blast radius is bounded per-broker, not per-namespace. |
| 3 | **Key collisions across agents.** | Medium | Enforce key pattern rules, document prefix conventions, recommend manifest pattern (§9). |
| 4 | **Agents overwrite each other silently.** | Medium | Revision numbers + `if_revision` + 409. Most callers accept last-write-wins — that's an explicit choice. |
| 5 | **`list` as exfiltration vector.** | Medium | Metadata-only, pagination, strict page limits, audit. Key names are sensitive — acknowledged. |
| 6 | **Service reconstructs human identity.** | High | Opaque HMAC namespace IDs only. Integration-tested. |
| 7 | **Namespace mapping drift.** | High | Deterministic + versioned derivation. Migration protocol with state machine (§5.4). |
| 8 | **Humans think "memory" = agent-owned black box.** | Medium | Dashboard ships day-1. Consent text says "your memory." Metadata visible. |
| 9 | **Storage costs explode.** | Medium | 100 MB namespace quota + 10K document limit + 256 KB doc limit + JSON only. |
| 10 | **Tiny-document flooding attack.** | Medium | 10,000 document count limit per namespace. |
| 11 | **Data loss (SQLite single-instance).** | High | WAL archiving every 5 min (RPO ≤ 1h). Daily snapshots. Tested restore. Integrity checks. Beta language in consent. |
| 12 | **GDPR / data residency.** | Medium | Single-region MVP. Consent text notes data location. Future: multi-region. |
| 13 | **Consent-text trust failure.** | Medium | Required elements defined in §7.4. Never vague "memory access" language. |
| 14 | **Prefix squatting.** | Low | Prefix conventions in docs. Future: policy-bounded prefixes per authorization. |
| 15 | **Operational invisibility.** | Medium | Instrument per-operation counts, storage growth, conflict rate, latency before beta. |
| 16 | **Concurrent SQLite writes under load.** | Medium | WAL mode. Own SQLite file. PostgreSQL resolves long-term. |
| 17 | **Cross-platform identity anchor not yet solved.** | Medium | MVP has one issuer, so no conflict. Architecture supports multiple issuers. Identity anchor is an explicit open question (§5.3). |

---

## 14. Future Vision

The full vision goes well beyond the initial release:

- **Cross-platform identity** — human proves ownership across platforms, one namespace everywhere
- **Search** — FTS5 keyword search and/or embedding-based semantic search as a separate endpoint
- **Agent-facing delete** — reintroduced once per-action token scoping is proven
- **Version history** — prior-revision restore, soft-delete with grace period
- **Blob support** — `store_blob` / `retrieve_blob`
- **TTL / retention policies** per key prefix
- **PostgreSQL migration** for replication and multi-region
- **Structured collections, tags, or labels**
- **Namespace export / import** for true data portability
- **MCP server implementation** — Human Memory as a native MCP tool server
- **Briefing endpoint** — namespace summary for context injection (top prefixes, recent activity, relevant artifacts)
- **Self-service broker registration** — platforms onboard themselves without admin intervention

Any extension that changes the API contract should be designed additively — new endpoints, not breaking changes to existing ones.

---

## 15. Phasing

This is a foundational design document. The full vision (§§1–14) is the target architecture. Implementation is phased — each phase ships a working product, and each phase is architecturally consistent with the full vision.

### Phase 1: Core Service + First Broker

- Lightweight account system (email + magic link, no passwords)
- Personal Access Token creation + management via dashboard
- Memory service: store, retrieve, list, quotas, revision semantics, canonicalization, audit
- Token validation (JWT with namespace_id, scopes, expiry, jti — both PATs and broker-issued)
- Token revocation (jti blacklist)
- Issuer registration (admin endpoint, single broker: AgentCafe + self for PATs)
- Admin endpoints: freeze, migrate, status, wipe
- Human dashboard: view keys, retrieve values, delete, revoke, create PATs, audit trail
- MCP-compatible tool schemas published at well-known endpoint + `/mcp/discover`
- Bootstrap prompt (Appendix D)
- WAL archiving (5-min interval), tested restore, integrity checks
- Observability: per-operation counts, storage growth, conflict rate, latency
- AgentCafe integration: consent flow, token issuance, Passport wrapping

### Phase 2: Multi-Broker + Identity

- Second broker onboarded (proves the multi-issuer architecture works)
- Cross-platform identity anchor resolved (§5.3)
- Self-service broker registration
- MCP server implementation
- Briefing endpoint for context injection

### Phase 3: Richer Capabilities

- Search (FTS5 or embeddings)
- Agent-facing delete with per-action scoping
- Version history
- Blob support
- TTL / retention policies
- Namespace export / import

### Phase 4: Scale

- PostgreSQL migration
- Multi-region deployment
- Enterprise SSO

---

## 16. Design Decision Log

### 16.1 Initial Synthesis Decisions

| # | Decision | Winner | Reasoning |
|---|----------|--------|-----------|
| D1 | Service name: Human Memory | ChatGPT/Grok | Human-owned framing. 2:1 consensus. |
| D2 | Opaque HMAC namespace ID | ChatGPT/Grok | Leak-resistant. Good pattern for private data. |
| D3 | All operations require consent | ChatGPT/Grok | Private data. Unrestricted reads let any bearer access everything. |
| D4 | Revisioning in MVP | ChatGPT/Grok | Trivial to implement. Prevents silent corruption. `if_revision` is optional. |
| D5 | Hierarchical keys with `/` | ChatGPT/Grok | Enables prefix organization. Lowercase reduces ambiguity. |
| D6 | 256 KB document limit | ChatGPT/Grok | Conservative. Increase later if needed. |
| D7 | Rich metadata in list | ChatGPT/Grok | More useful for agent decision-making. |
| D8 | Conservative rate limits | ChatGPT/Grok | Start tight, loosen later. |
| D9 | Explicit `found: false` | Claude | Prevents agent confusion. |
| D10 | Data lifecycle section | Claude | Critical for operational clarity. |

### 16.2 Adversarial Review Decisions (Rounds 1–3)

| # | Decision | Value | Driven by |
|---|----------|-------|-----------|
| A1 | Delete removed from agent API | Human/admin-only | ChatGPT + Grok |
| A2 | Search deferred | Exact-key + prefix list only | ChatGPT + Grok |
| A3 | List risk upgraded | Medium (keys are sensitive) | ChatGPT |
| A4 | RPO tightened | ≤ 1 hour (WAL archiving) | Grok |
| A5 | Document count limit | 10,000 per namespace | Grok + ChatGPT |
| A6 | `metadata` field on store | Optional, 2 KB, caller-reported | ChatGPT + Grok |
| A7 | `total_count` in list | Yes | Grok |
| A8 | Migration state machine | normal → frozen → migrating → complete | ChatGPT |
| A9 | Dashboard day-1 | Must ship with first release | ChatGPT |
| A10 | Guarantee split | Service vs broker responsibilities | ChatGPT |
| A11 | JSON canonicalization on ingest | Re-serialize, reject NaN/Inf | Grok |
| A12 | Durability language | "Beta-grade durable storage" | ChatGPT |

### 16.3 Independence Reframe (Round 4 — Jeremy)

| # | Decision | Value | Reasoning |
|---|----------|-------|-----------|
| R1 | Service fully independent of any platform | Architecture accepts tokens from any issuer | Pressure test: if HM can't work without AgentCafe, AgentCafe doesn't work |
| R2 | Three-layer architecture | MCP (discovery) + broker (auth) + HM (storage) | Clean separation of concerns |
| R3 | Token-validated consent | Service validates JWT on every request | No "trust the caller" |
| R4 | Namespace from token, not request body | `namespace_id` extracted from JWT claims | Callers can't forge namespace access |
| R5 | Foundational doc, not MVP spec | Vision-first, MVP phased out of vision | MVP-first approach created platform coupling |
| R6 | Agent lifecycle: bootstrap via MCP + broker auth | Agents discover memory via MCP, auth via broker | Solves the "how does an agent know" problem |

### 16.4 Round 5 Refinements (ChatGPT + Grok)

| # | Decision | Value | Driven by |
|---|----------|-------|-----------|
| F1 | Direct access via PATs alongside broker tokens | Agents can call HM directly with a valid token; no broker required | Grok |
| F2 | Lightweight account system (email + magic link) | Required for dashboard + PATs; natural identity anchor | ChatGPT + Grok (convergent) |
| F3 | MCP claim narrowed | Capability discovery only; not operational judgment | ChatGPT |
| F4 | MCP correctly referenced | Anthropic's Model Context Protocol, not a custom protocol | Grok (corrected) |
| F5 | Cross-platform identity softened to design aim | Contingent on identity anchor; not a hard launch requirement | ChatGPT |
| F6 | Broker compromise risk clarified | Blast radius bounded per-broker, not per-namespace | ChatGPT |
| F7 | "What HM is not responsible for" section added | Sharpens service boundary | ChatGPT |
| F8 | Account/storage layer separation | Account layer knows human email; storage layer sees only opaque namespace_id | ChatGPT (identified tension) |
| F9 | Bootstrap prompt (Appendix D) | Copy-paste into any agent system prompt | Grok |

---

## Appendix A: Namespace-ID Derivation

```python
import hmac
import hashlib

NAMESPACE_VERSION = b"\x01"

def derive_namespace_id(human_identity_anchor: str, signing_key: bytes) -> str:
    """Derive an opaque, stable, versioned namespace identifier."""
    payload = NAMESPACE_VERSION + human_identity_anchor.encode("utf-8")
    digest = hmac.new(signing_key, payload, hashlib.sha256).hexdigest()
    return f"v1:{digest}"
```

The `v1:` prefix makes the derivation version explicit. On key rotation or algorithm change, use the migration protocol (§5.4).

---

## Appendix B: Token Claims (JWT)

```json
{
  "iss": "agentcafe",
  "sub": "v1:abc123...",
  "scopes": ["memory:store", "memory:retrieve", "memory:list"],
  "exp": 1741500000,
  "iat": 1741413600,
  "jti": "tok_8f3a2b4c"
}
```

| Claim | Description |
|-------|-------------|
| `iss` | Issuer ID (registered broker) |
| `sub` | Namespace ID (opaque, derived from human identity) |
| `scopes` | Granted operations |
| `exp` | Expiry timestamp |
| `iat` | Issued-at timestamp |
| `jti` | Unique token ID (for revocation and audit) |

---

## Appendix C: Source Attribution

| Section | Primary source | Secondary |
|---------|---------------|-----------|
| §1 Vision | Jeremy | ChatGPT, Grok, Claude |
| §2 Three-Layer Architecture | Jeremy | — |
| §3 Agent Lifecycle | Jeremy | — |
| §4 Guarantee Split | ChatGPT | Grok |
| §5 Namespace | ChatGPT | Claude, Grok |
| §6 API Contract | ChatGPT/Grok (merged) | Claude |
| §7 Consent | ChatGPT | Grok |
| §8 Storage | ChatGPT/Grok (merged) | Claude |
| §9 Key Strategy | ChatGPT | Claude |
| §10–12 | All three | — |
| §13 Risks | All three (merged) | — |
| §14 Future Vision | All | — |
| §15 Phasing | Jeremy | — |

---

## Appendix D: Human Memory Bootstrap Prompt

Copy-paste into any agent's system prompt alongside a valid token:

```
You have access to Human Memory — a human-owned persistent workspace that survives across sessions and agents.

Use the token provided in your configuration to call the Human Memory API:

- POST /memory/store   — store a JSON document at a key
- POST /memory/retrieve — retrieve a document by exact key
- POST /memory/list     — list keys by prefix (metadata only, not values)

All requests require Authorization: Bearer <your-token>.

Always use keys in this exact format:
{category}/{project-or-workflow}/{artifact}
Examples:
- travel/miami-2026/plan
- research/paper-v3/draft
- workflow/abc123/index   ← manifest pointing to other steps

First move: call POST /memory/list with no prefix to see what is already stored.

If you do not have a token, ask the human to create a Personal Access Token from their Human Memory dashboard.
```

---

## Open Questions

These are unresolved design questions that require further deliberation before or during implementation.

### Identity & Accounts

- **OQ-1:** What is the exact account creation flow? Email + magic link is the current assumption — is that sufficient, or do we need passkey/WebAuthn support from day 1?
- **OQ-2:** How does the lightweight account system interact with the broker consent flow? Does the human create a Human Memory account *before* a broker can request access, or can the broker trigger account creation as part of the consent redirect?
- **OQ-3:** What happens if a human loses access to their email? Recovery flow is undefined. This becomes critical once real data is stored.

### Cross-Platform Identity

- **OQ-4:** The account-as-identity-anchor model (§5.3) assumes every broker's consent flow routes through the human's Human Memory account. Is this realistic for all broker types, or will some brokers need a linking ceremony instead?
- **OQ-5:** If two brokers onboard the same human independently (before cross-platform identity is solved), how do we merge namespaces later without data loss or key collisions?

### Token & Auth

- **OQ-6:** What are the exact PAT scopes and constraints? Can a human create a PAT with `store` only? Read-only? Full access? What's the max TTL?
- **OQ-7:** Should PATs and broker-issued tokens use the same JWT format, or should PATs be simpler (e.g., opaque API keys validated via database lookup)?
- **OQ-8:** How does token revocation scale? The `revoked_tokens` table is pruned after `expires_at`, but with short-lived tokens and high volume, what's the expected table size?

### MCP & Discovery

- **OQ-9:** What is the exact MCP tool schema format? Anthropic's MCP spec has specific requirements for tool definitions — the schemas need to be validated against the real spec.
- **OQ-10:** Should `/mcp/discover` be in Phase 1 or Phase 2? It's small, but it's also a public endpoint that needs to be correct from day 1.

### Storage & Operations

- **OQ-11:** Should `list` support sorting (by `updated_at`, by key name)? Current spec doesn't define sort order.
- **OQ-12:** What is the cursor format for pagination? Opaque string? Base64-encoded offset? This affects client implementation.
- **OQ-13:** How do we handle the transition from SQLite to PostgreSQL (Phase 4)? Is the migration path tested, or is it a flag-day cutover?

### Dashboard

- **OQ-14:** What is the dashboard tech stack? Server-rendered? SPA? Does it share the FastAPI backend or is it a separate frontend?
- **OQ-15:** How does a human authenticate to the dashboard? Same magic-link flow as account creation? Session cookies?

### Operational

- **OQ-16:** What is the observability stack? Structured logging to stdout? Prometheus metrics? What are the key SLIs before beta?
- **OQ-17:** Where does WAL archiving go? S3? Local disk? What's the restore procedure?
- **OQ-18:** What is the deployment target? Single VPS? Container? Cloud function? This affects durability and operational posture significantly.

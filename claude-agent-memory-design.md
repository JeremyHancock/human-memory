# Agent Memory Service — Guiding Design Doc

**First Real Service for AgentCafe**
**Phase 8.2 (post-Company Cards)**
**Date:** March 8, 2026
**Owner:** Jeremy
**Status:** Adversarial review by Claude — refined version

---

## 1. Vision & Strategic Purpose

Agent Memory is the Cafe's first real, production-grade service.

It provides **human-owned persistent state** for autonomous agents — a neutral key-value store that survives across sessions, across agents, across LLM providers, and across machines.

**Why this service first** (locked consensus from Grok/Claude/ChatGPT reviews):
- Every autonomous agent dies without memory. Today they lose everything when the context window ends or the process is killed.
- It is the only service genuinely missing from the open web and from local device storage.
- It demonstrates the full Passport V2 + Company Cards flow in the most natural way possible.
- It creates recurring agent traffic and turns every agent into a natural upsell surface for other Cafe services.
- Zero third-party API dependencies — we build and host it ourselves.

This is not chat history. It is not a second brain for humans. It is infrastructure that lets ephemeral agents hand real workflow state to their future selves or to other agents, under explicit, revocable human control.

**Naming (from ChatGPT §9.5 reframe):** Human-facing text uses "Human-owned memory for agents" — emphasizing human control, multi-agent access, and cross-platform persistence. Agent-facing text uses "Agent Memory" — matching what agents will search for.

---

## 2. Core Principles (locked)

1. **Human-owned, never agent-owned.** Every namespace belongs to a human account. Agents get access only via a Company Card (or per-action consent fallback).
2. **JSON-first, additive forever.** Start with simple JSON documents (exactly what agents already produce). Future binary/file support is additive via Menu extension (ADR-009).
3. **Keyword search built-in; semantic search is a future extension.** MVP supports exact-key retrieval and prefix-filtered listing. Semantic search (embedding + vector index) is a Phase 9 additive extension requiring its own ADR — it adds a C extension dependency (sqlite-vss) and a paid embedding API, neither of which belong in MVP.
4. **Cafe proxy everything.** All reads/writes go through the existing `/cafe/order` path — double validation, audit chain, rate limits, and risk-tier ceilings.
5. **We stay out of content decisions.** The human card policy is the only gate. We do not curate, filter, or moderate stored data.
6. **Last-write-wins.** No CRDT, no conflict resolution, no locking. Concurrent writes to the same key resolve by timestamp. Versioning is a future extension.

---

## 3. Namespace Isolation Model

A namespace is identified by `human_id`. All keys written under a human's authorization live in the same namespace, regardless of which agent wrote them or which Company Card authorized the access.

**Implications:**
- Agent A (authorized by Alice) writes key `miami-trip`. Agent B (also authorized by Alice) can read `miami-trip`. This is the intended "agent handoff" use case.
- Agent C (authorized by Bob) cannot see Alice's namespace. Namespace isolation is absolute.
- If Alice revokes her Company Card, all agents lose access to her namespace. The data persists but is inaccessible until a new card is created.
- Multiple cards for the same human and service are not supported. One card per human per company.

**Why `human_identifier_field` is null:** The memory backend is Cafe-owned. The Cafe already knows `human_id` from the Passport token — no field inspection needed. The backend never receives human identity (per ADR-024); the Cafe injects `human_id` into the namespace lookup internally. This is the one case where identity verification is trivially satisfied by the proxy architecture itself.

---

## 4. Menu Definition (single source of truth)

This is the canonical Menu entry that will live in `agentcafe/db/services/memory-menu.json` after publish. All fields comply with the locked Menu format (AGENT_CONTEXT.md §2), ADR-009, ADR-015, and ADR-023.

```json
{
  "service_id": "agentcafe-memory",
  "name": "Agent Memory",
  "category": "memory",
  "capability_tags": ["persistent-state", "cross-session", "key-value", "agent-handoff"],
  "description": "Human-owned persistent storage for autonomous agents. Store and retrieve structured data across sessions with explicit human consent.",
  "actions": [
    {
      "action_id": "store",
      "description": "Store or update a JSON document under a key in the human's namespace. Creates the key if it doesn't exist; overwrites if it does (last-write-wins).",
      "example_response": { "status": "stored", "key": "miami-trip-2026-03", "size_bytes": 1248, "namespace_used_bytes": 24800 },
      "required_inputs": [
        { "name": "key", "type": "string", "description": "Unique key within the namespace. 1-256 chars, alphanumeric + hyphens + underscores + dots.", "example": "miami-trip-2026-03" },
        { "name": "value", "type": "object", "description": "Any JSON-serializable data (max 1 MB per document).", "example": { "destination": "Miami", "dates": "March 15-20", "budget": 2500 } }
      ],
      "cost": {
        "human_authorization_required": true,
        "limits": { "rate_limit": "120/minute" }
      },
      "risk_tier": "medium",
      "human_identifier_field": null,
      "constraints_schema": {
        "type": "object",
        "properties": {
          "max_storage_mb": { "type": "number", "description": "Maximum total storage in MB", "default": 100 },
          "max_document_size_mb": { "type": "number", "description": "Maximum single document size in MB", "default": 1 }
        }
      }
    },
    {
      "action_id": "retrieve",
      "description": "Retrieve a document by exact key from the human's namespace.",
      "example_response": { "found": true, "key": "miami-trip-2026-03", "value": { "destination": "Miami", "dates": "March 15-20", "budget": 2500 }, "updated_at": "2026-03-08T14:30:00Z", "size_bytes": 1248 },
      "required_inputs": [
        { "name": "key", "type": "string", "description": "Exact key to retrieve.", "example": "miami-trip-2026-03" }
      ],
      "cost": {
        "human_authorization_required": false,
        "limits": { "rate_limit": "300/minute" }
      },
      "risk_tier": "low",
      "human_identifier_field": null
    },
    {
      "action_id": "list",
      "description": "List keys in the human's namespace with optional prefix filter. Returns keys in alphabetical order, paginated.",
      "example_response": { "keys": ["miami-trip-2026-03", "research-xyz"], "total": 2, "cursor": null },
      "required_inputs": [
        { "name": "prefix", "type": "string", "description": "Optional prefix filter. Only keys starting with this string are returned.", "example": "miami-" },
        { "name": "cursor", "type": "string", "description": "Pagination cursor from a previous response. Omit for the first page.", "example": null },
        { "name": "max_results", "type": "integer", "description": "Maximum number of keys to return (default 100, max 1000).", "example": 100 }
      ],
      "cost": {
        "human_authorization_required": false,
        "limits": { "rate_limit": "300/minute" }
      },
      "risk_tier": "low",
      "human_identifier_field": null
    },
    {
      "action_id": "delete",
      "description": "Permanently delete a document by key. This action requires per-action human consent even if a Company Card exists (high risk — card does not bypass).",
      "example_response": { "status": "deleted", "key": "miami-trip-2026-03" },
      "required_inputs": [
        { "name": "key", "type": "string", "description": "Key to delete.", "example": "miami-trip-2026-03" }
      ],
      "cost": {
        "human_authorization_required": true,
        "limits": { "rate_limit": "30/minute" }
      },
      "risk_tier": "high",
      "human_identifier_field": null,
      "constraints_schema": {
        "type": "object",
        "properties": {
          "allow_bulk_delete": { "type": "boolean", "description": "Whether the agent can delete multiple keys in sequence without re-approving each", "default": false }
        }
      }
    }
  ]
}
```

**Key validation rules:** Keys must be 1–256 characters, matching `^[a-zA-Z0-9][a-zA-Z0-9._-]*$`. No leading dots, no `..`, no `/`, no whitespace, no null bytes. Invalid keys receive 422.

---

## 5. Consent & Authorization Flow (uses existing primitives)

- **Default path (no card):** Standard per-action Tier-2 consent for every store/delete. Retrieve and list are Tier-1 (agent self-requests).
- **Preferred path (Company Card):** Human adds an "Agent Memory" card once. Low-risk actions (retrieve, list) are always Tier-1. Medium-risk actions (store) auto-approve under the card. **High-risk actions (delete) always punch through to per-action consent** — the card does not bypass this. Token ceiling for delete: 5 minutes (ADR-024 high-risk ceiling).
- **First-use confirmation:** On the very first real write after card creation, human gets a lightweight prompt (ADR-028 §5).
- **Consent text example** (Cafe-authored, shown to human):
  > "Your agent wants to store and retrieve persistent data under your AgentCafe account. This lets it remember research, hand off work to other agents, and continue across sessions.
  > Scope: store, retrieve, list (delete requires separate approval each time)
  > Storage limit: 100 MB total
  > Duration: 90 days (you choose)
  > First-use confirmation: ON
  > You can revoke at any time in your Tab."

---

## 6. Storage & Technical Implementation

- **Deployment:** New backend module within the monorepo at `agentcafe/memory_backend/`. Runs as an in-process FastAPI sub-app (same pattern as demo backends). Onboarded through the wizard using the Menu JSON above. In production, served on a separate internal port behind the Cafe proxy. No separate repo, no separate Docker image, no separate CI/CD.
- **Database:** New SQLite table (`memory_entries`) added via migration 0011:
  ```sql
  CREATE TABLE memory_entries (
      id TEXT PRIMARY KEY,
      human_id TEXT NOT NULL,
      key TEXT NOT NULL,
      value_json TEXT NOT NULL,
      size_bytes INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT (datetime('now')),
      updated_at TEXT NOT NULL DEFAULT (datetime('now')),
      UNIQUE(human_id, key)
  );
  CREATE INDEX idx_memory_human_id ON memory_entries(human_id);
  CREATE INDEX idx_memory_human_key_prefix ON memory_entries(human_id, key);
  ```
- **Quota enforcement:** Enforced at the backend level, not the card policy engine. On every `store`, the backend queries `SELECT SUM(size_bytes) FROM memory_entries WHERE human_id = ?`. If adding the new document would exceed the configured limit (default 100 MB per human, configurable via `MEMORY_QUOTA_MB` env var), the backend returns 413 with `{ "error": "quota_exceeded", "used_bytes": N, "limit_bytes": M }`. The Cafe proxy passes this through as a failed order.
- **Document size limit:** 1 MB per document, enforced at the backend. Rejects with 413.
- **Size calculation:** `size_bytes = len(json.dumps(value, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))`. Deterministic, minimal, UTF-8.
- **Search (MVP):** Exact-key lookup via `retrieve`. Prefix-filtered listing via `list`. No semantic/vector search in MVP.
- **Search (Phase 9):** Semantic search via LiteLLM embeddings + sqlite-vss. Requires separate ADR. Adds a new `search` action to the Menu (additive per ADR-009). Does not modify existing actions.
- **Audit:** Every operation creates a full entry in the tamper-evident audit chain (already built). The audit log records `service_id: agentcafe-memory`, `action_id`, `human_id` (hashed), key, and size — but never the stored value itself.

---

## 7. Data Lifecycle

- **Card expiry:** When a Company Card expires, all tokens issued under it become invalid. Stored data persists but is inaccessible until the human creates a new card. Data is never auto-deleted on card expiry.
- **Card revocation:** Same as expiry — data persists, access revoked.
- **Data retention:** Stored data has no automatic TTL in MVP. Data persists until explicitly deleted via the `delete` action or until the human requests a full namespace wipe (future feature).
- **Human account deletion:** Full namespace wipe. All keys and values deleted. Audit log entries retained (they contain no stored values).
- **Future: namespace export/delete** — one-click download all data as JSON + one-click full wipe. Phase 9.

---

## 8. Human Dashboard View (in the Tab)

```
Alice's Tab ☕
├── Agent Memory             [card added March 8]
│   ├── Used: 2.4 MB / 100 MB
│   ├── Keys: 17
│   ├── Last write: 3 hours ago
│   ├── Duration: 90 days (expires June 6)
│   ├── First-use confirmation: ON
│   ├── Delete access: requires per-action approval
│   └── Activity: 12 stores, 34 retrieves this month
│
├── StayRight Hotels         [card added March 6]
...
```

One-click "View keys" expands to a searchable list showing key names, sizes, and last-updated timestamps. **Values are not shown in the dashboard** — the human sees metadata only. Future: value preview toggle.

---

## 9. Security & Privacy (aligned with threat model v1.4)

- All access gated by Passport V2 + card policy. No backdoors.
- Namespace isolation: `human_id` is the sole partition key. Cross-human reads are impossible by schema (UNIQUE constraint on `(human_id, key)`).
- No backend ever sees human identity (per ADR-024). The Cafe proxy resolves `human_id` from the Passport token and injects it into the backend request internally.
- Audit log immutable and human-visible. Stores operation metadata, never stored values.
- We do **not** inspect or moderate content — human card policy is the only rule.
- Key validation prevents path traversal, injection, and namespace pollution.
- Delete is high-risk with per-action consent — no bulk wipe via card auto-approval.
- Future: one-click full namespace export/delete.

---

## 10. Future Extensions (additive only)

- **Phase 9:** `search` action — semantic search via embeddings + sqlite-vss. New Menu action, requires ADR.
- **Phase 9:** `store_blob` action — binary files with size limits. New Menu action, requires ADR.
- **Phase 9:** Version history per key (append-only log with configurable retention).
- **Phase 9:** Namespace export/delete for humans.
- **Phase 10:** Agent-to-agent messaging on top of the same store.

All extensions require a new Menu action + ADR.

---

## 11. Implementation Plan

1. **Migration 0011:** `memory_entries` table (schema above).
2. **Backend module:** `agentcafe/memory_backend/app.py` — FastAPI app with 4 endpoints (`POST /store`, `GET /retrieve`, `GET /list`, `POST /delete`). Follows the same pattern as `demo_backends/hotel.py`. Key validation, quota enforcement, document size limits, pagination.
3. **Menu JSON:** `agentcafe/db/services/memory-menu.json` — the canonical entry above.
4. **Proxy config seed:** Add proxy configs for all 4 actions to `seed.py` (or onboard via wizard — see step 5).
5. **Wizard dogfood:** Onboard Agent Memory through the company wizard on the live site. This is the first real test of the wizard with a real service. Use the Cafe's own company account. **Note:** The 7-day quarantine applies. During quarantine, all actions (including low-risk reads) require Tier-2 consent. Plan for this — it's correct behavior, not a bug.
6. **Tests:** `tests/test_memory.py` — at minimum: store/retrieve round-trip, key validation (reject invalid keys), quota enforcement (reject when full), document size limit, list with pagination, list with prefix filter, delete, namespace isolation (human A can't read human B's data), concurrent writes to same key (last-write-wins), store updates existing key, retrieve nonexistent key (returns `{"found": false}`).
7. **Dashboard integration:** Add memory-specific summary to the Tab view (used/total, key count, last write).
8. **MCP visibility:** Once published to the Menu, Agent Memory auto-appears in `cafe.search` results. No MCP adapter changes needed.
9. **Ship.**

---

## 12. Risks & Mitigations (adversarial)

| # | Risk | Severity | Mitigation |
|---|------|----------|------------|
| 1 | **Humans worry about "another cloud storage."** | Medium | Position as "human-owned memory for your agents" + instant revocation + full audit visibility. Data never shared across humans. Dashboard shows metadata, not values. |
| 2 | **Storage costs explode.** | Medium | Per-human quota (100 MB default, configurable). Document size limit (1 MB). Future: tiered pricing or paid quota increases. |
| 3 | **Agents store garbage.** | Low | We stay out of content moderation — humans control the card. Quota limits bound the damage. |
| 4 | **Abuse as free cloud storage (humans upload files via agents).** | Medium | JSON-only (no binary). 1 MB document limit. 100 MB total. Rate limits on store (120/min). If abuse patterns emerge, add heuristics (e.g., reject base64 blobs above a threshold). Not MVP. |
| 5 | **Data loss — SQLite single-instance, no replication.** | High | Known limitation of the MVP stack (AGENT_CONTEXT.md §9.1). SQLite persistent volume on Fly.io has daily snapshots. Phase 9 PostgreSQL migration adds replication. Consent text should include "beta" language until replication exists. Do not promise durability we can't deliver. |
| 6 | **GDPR / data residency.** | Medium | MVP runs on Fly.io US-East. No EU data residency guarantee. Add a note to consent text: "Data stored in the United States." Phase 9: multi-region deployment with region selection per namespace. |
| 7 | **7-day quarantine on the Cafe's own service.** | Low | The Cafe eats its own dogfood. During quarantine, all actions require full Tier-2 consent. After quarantine lifts, cards work normally. Alternatively: admin manual quarantine lift for the Cafe's own services (already supported via admin endpoint). Admin-lift is acceptable for our own service since we trust our own backend — but document it explicitly. |
| 8 | **Key squatting / namespace pollution by rogue agents.** | Medium | Key names are human-invisible in MVP (agents choose them). A rogue agent authorized by Alice could fill her namespace with garbage keys. The quota limits the damage. Future: key allowlists or prefix reservations per card. |
| 9 | **No backup/restore story.** | High | Document the restore procedure before launch. Test it. Add periodic integrity checks (`PRAGMA integrity_check`). Phase 9 PostgreSQL solves this properly. |
| 10 | **Concurrent SQLite writes under load.** | Medium | Use WAL mode (already set). If write contention becomes measurable, the memory backend gets its own SQLite file (separate from `agentcafe.db`). Phase 9 PostgreSQL solves this. |
| 11 | **Card policy engine doesn't exist yet (Phase 8.1 dependency).** | High | Memory service must work without cards (per-action consent fallback). Test both paths: with card and without card. The Menu definition is card-independent. |
| 12 | **Agent confusion: `retrieve` returns 404 vs. `{"found": false}`.** | Medium | Backend returns 200 with `{"found": false, "key": "..."}` for missing keys. Never 404 for valid requests. Reserve 404 for genuinely unknown routes. |
| 13 | **Semantic search quality (Phase 9) degrades with scale.** | Low | Deferred to Phase 9 ADR. Not an MVP concern. |

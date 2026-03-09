from pathlib import Path

content = """1. **Summary of changes**
- Renamed the service from **Agent Memory** to **Human Memory** throughout. Grok was right on this point. The human-owned framing should be explicit everywhere, because trust and positioning are part of the product, not marketing garnish.
- Fixed the phase label to **8.2** so it matches the locked sequencing: Company Cards first, then Memory, then MCP.
- Replaced the misleading “canonical Menu entry lives in `agentcafe/db/services/memory-menu.json`” language. This service is supposed to prove the platform, so it must be authored and onboarded through the normal wizard flow, not described like a hand-installed core-repo exception.
- Kept the explicit rule that `retrieve` accepts **exactly one of** `key` or `query`. Ambiguous contracts are poison for autonomous agents.
- Added a dedicated subsection for **opaque namespace / subject injection**. This was not optional; it is the core mechanism that lets the backend isolate memory without ever seeing human identity.
- Removed the bogus **SQLite `JSONB`** wording. The MVP store is SQLite with JSON stored as text plus SQLite JSON support.
- Rejected the claim that storage quotas are fully enforced by the card engine. Card policy can carry limits, but the memory service itself must enforce namespace bytes, per-document bytes, and revision behavior.
- Kept **service-side revisioning / optimistic concurrency**. Without it, agents will silently overwrite each other’s state.
- Kept **pagination and bounded results** for `list` and query retrieval. Otherwise the service becomes an exfiltration endpoint and a token bomb.
- Tightened `list` so it returns **metadata only**, not values.
- Tightened consent copy so it no longer falsely says **“all actions”** while also claiming delete still punches through.
- Kept the MVP retrieval design grounded: exact-key retrieval first, hybrid text search for query mode, optional embedding rerank later. The first real service should work reliably without betting the whole contract on embedding calls.
- Expanded risks to include namespace collision, data stomping, unbounded retrieval, quota ambiguity, subject-mapping drift, and deletion regret.

2. **Refined full Guiding Design Doc**

# Human Memory Service — Guiding Design Doc

**First Real Service for AgentCafe**  
**Phase 8.2 (post-Company Cards)**  
**Date:** March 8, 2026  
**Owner:** Jeremy  
**Status:** Adversarially revised — aligned to locked Phase 8 / ADR-023 / ADR-024 / ADR-027 / ADR-028 / ADR-029 decisions

## 1. Vision & Strategic Purpose (refined)

Human Memory is the Cafe’s first real, production-grade service.

It provides **human-owned persistent state for agents**: private workflow memory that survives across sessions, across agents, across LLM providers, and across machines, while remaining controlled by the human through AgentCafe’s authorization layer.

This service exists to prove the actual product thesis: the consent and authorization layer is the product, services are the bootstrap strategy, and the first real service should live in a zone where the browser is weak and AgentCafe is strong: persistent state, authorization, and cross-session coordination.

**Why this service first**
- Persistent memory was identified as the strongest first real service because it is genuinely useful to autonomous agents, cannot be replaced by “the open web,” naturally demonstrates the Passport / Company Card flow, has no third-party partnership dependency, and creates recurring traffic instead of one-off lookups.
- Phase 8 explicitly locks Human Memory as the first real onboarded service, developed as a separate project/repo and onboarded through the standard wizard.
- This supports the broader product direction that the Cafe’s value is the human-authorized delegation layer, not the services themselves.

This is **not** chat history. It is **not** a second-brain app for humans. It is infrastructure for private, human-scoped, agent-accessible workflow state.

## 2. Core Principles (locked)

1. **Human-owned, never agent-owned.** Every memory namespace belongs to a human account, not to an agent identity. Agent identity remains out of scope; authorization is bearer-based.
2. **JSON-first, additive forever.** MVP supports JSON documents only. Blob/file support is additive later.
3. **Cafe proxy everything.** All reads and writes go through `POST /cafe/order`, with the existing double-validation chain, audit logging, and policy enforcement. Agents never touch backend URLs or backend credentials.
4. **Private data still requires human authorization even when the action is a read.** `retrieve` and `list` are lower risk than `delete`, but they are not public Tier-1 reads. This service handles private human-scoped data.
5. **Content-neutral at the service layer.** The memory service does not curate user content or make application-level content judgments. Platform-wide abuse controls remain a separate concern.
6. **Agent-usable contracts beat cleverness.** No ambiguous responses, no overloaded hidden behavior, no unbounded result sets, and no silent last-write-wins without revision checks.
7. **Dogfood the platform.** Human Memory is a separate service/repo deployed independently and onboarded through the wizard like any other real service.

## 3. Menu Definition (service-authored candidate, published through the wizard)

This is the target service definition for onboarding. It is **not** hand-edited into the core Cafe repo. The service is onboarded through the standard Company Onboarding Wizard, which publishes the final menu entry through the normal flow.

```json
{
  "service_id": "agentcafe-memory",
  "name": "Human Memory",
  "category": "memory",
  "capability_tags": [
    "persistent-state",
    "cross-session",
    "semantic-retrieval",
    "agent-handoff",
    "human-owned-memory"
  ],
  "description": "Human-owned persistent JSON memory for agents. Store, retrieve, search, list, and delete structured state under explicit human authorization.",
  "actions": [
    {
      "action_id": "store",
      "description": "Create or replace a JSON document at an exact key in the human's memory namespace.",
      "example_response": {
        "status": "stored",
        "key": "travel/miami-trip-2026/notes",
        "revision": 4,
        "size_bytes": 1248
      },
      "cost": {
        "human_authorization_required": true,
        "limits": {
          "rate_limit": "60/minute"
        }
      },
      "required_inputs": [
        {
          "name": "key",
          "type": "string",
          "description": "Exact document key. Must match ^[a-z0-9][a-z0-9/_-]{2,127}$ and should use prefixes like 'project/x' or 'travel/y'.",
          "example": "travel/miami-trip-2026/notes"
        },
        {
          "name": "value",
          "type": "object",
          "description": "JSON document to store.",
          "example": {
            "hotel_candidates": ["Oceanview", "Seabreeze"],
            "budget": 1500
          }
        },
        {
          "name": "if_revision",
          "type": "integer",
          "description": "Optional optimistic concurrency check. If provided, store succeeds only when the current revision matches.",
          "example": 3
        }
      ],
      "risk_tier": "medium",
      "human_identifier_field": null,
      "constraints_schema": {
        "type": "object",
        "properties": {
          "max_namespace_bytes": { "type": "integer", "minimum": 1048576 },
          "max_document_bytes": { "type": "integer", "minimum": 1024 },
          "allow_delete": { "type": "boolean" }
        },
        "additionalProperties": false
      },
      "account_linking_required": false,
      "self_only": true
    },
    {
      "action_id": "retrieve",
      "description": "Retrieve memory by exact key or by semantic text query. Exactly one of 'key' or 'query' is required.",
      "example_response": {
        "mode": "exact",
        "found": true,
        "key": "travel/miami-trip-2026/notes",
        "revision": 4,
        "value": {
          "hotel_candidates": ["Oceanview", "Seabreeze"],
          "budget": 1500
        }
      },
      "cost": {
        "human_authorization_required": true,
        "limits": {
          "rate_limit": "120/minute"
        }
      },
      "required_inputs": [
        {
          "name": "key",
          "type": "string",
          "description": "Exact key to fetch. Optional if using 'query'.",
          "example": "travel/miami-trip-2026/notes"
        },
        {
          "name": "query",
          "type": "string",
          "description": "Natural-language search query. Optional if using 'key'.",
          "example": "notes about Miami hotel budget"
        },
        {
          "name": "limit",
          "type": "integer",
          "description": "Optional max results for semantic retrieval. Ignored for exact-key retrieval. Default 5, max 20.",
          "example": 5
        }
      ],
      "risk_tier": "low",
      "human_identifier_field": null,
      "constraints_schema": null,
      "account_linking_required": false,
      "self_only": true
    },
    {
      "action_id": "list",
      "description": "List keys in the human's namespace, optionally filtered by prefix, with pagination.",
      "example_response": {
        "keys": [
          {
            "key": "travel/miami-trip-2026/notes",
            "revision": 4,
            "size_bytes": 1248,
            "updated_at": "2026-03-08T15:13:00Z"
          }
        ],
        "next_cursor": null
      },
      "cost": {
        "human_authorization_required": true,
        "limits": {
          "rate_limit": "120/minute"
        }
      },
      "required_inputs": [
        {
          "name": "prefix",
          "type": "string",
          "description": "Optional key prefix filter.",
          "example": "travel/miami-trip-2026/"
        },
        {
          "name": "limit",
          "type": "integer",
          "description": "Optional page size. Default 50, max 200.",
          "example": 50
        },
        {
          "name": "cursor",
          "type": "string",
          "description": "Optional pagination cursor from a previous list response.",
          "example": "eyJvZmZzZXQiOjUwfQ=="
        }
      ],
      "risk_tier": "low",
      "human_identifier_field": null,
      "constraints_schema": null,
      "account_linking_required": false,
      "self_only": true
    },
    {
      "action_id": "delete",
      "description": "Delete a document by exact key. Optional revision check supported.",
      "example_response": {
        "status": "deleted",
        "key": "travel/miami-trip-2026/notes",
        "deleted_revision": 4
      },
      "cost": {
        "human_authorization_required": true,
        "limits": {
          "rate_limit": "10/minute"
        }
      },
      "required_inputs": [
        {
          "name": "key",
          "type": "string",
          "description": "Exact key to delete.",
          "example": "travel/miami-trip-2026/notes"
        },
        {
          "name": "if_revision",
          "type": "integer",
          "description": "Optional optimistic concurrency check. If provided, delete succeeds only when the current revision matches.",
          "example": 4
        }
      ],
      "risk_tier": "high",
      "human_identifier_field": null,
      "constraints_schema": null,
      "account_linking_required": false,
      "self_only": true
    }
  ]
}
```

**Contract notes**
- All four actions require human authorization because all four operate on private human-scoped memory.
- `retrieve` is intentionally one-of: exact key or semantic query. The backend must reject requests that provide both or neither with a clear 422.
- `list` returns metadata only, never document values.
- `delete` is exact-key only and remains high risk.

## 4. Consent & Authorization Flow (uses existing primitives)

- **No standing card:** Agent initiates a consent request for the service. Since this service handles private user memory, even read operations require human authorization.
- **Preferred path:** Human adds a Human Memory Company Card once. Low/medium actions (`retrieve`, `list`, `store`) are covered within the card constraints. `delete` remains a punch-through action requiring explicit per-action approval unless a later ADR changes that.
- **First-use confirmation:** Optional and per-card, not a hidden one-off write prompt. The first real action under a new card can require lightweight confirmation.
- **Consent text example:**

> “Your agent wants access to Human Memory under your AgentCafe account. This allows it to store, retrieve, list, and search JSON memory that belongs to you.  
> Included actions: store, retrieve, list  
> Excluded action: delete (always asks)  
> Namespace limit: 100 MB  
> Max document size: 256 KB  
> Duration: 90 days  
> First-use confirmation: ON”

- **Bearer model alignment:** The approval authorizes the bearer to act within the policy. No agent identity is assumed or trusted.

## 5. Storage & Technical Implementation

- **Deployment model:** Separate FastAPI service, separate repo, separate deployment. It is onboarded to AgentCafe through the normal wizard like any other real service.
- **Transport path:** Agents only use AgentCafe’s public Menu and `POST /cafe/order`. The Cafe proxies requests to the memory backend.
- **Authentication of backend calls:** The memory service accepts requests only from the Cafe using the existing backend-auth injection pattern. Direct public use of the memory backend is out of scope for MVP.
- **Database (MVP):**
  - SQLite
  - `memory_entries` table:
    - `subject_id`
    - `key`
    - `value_json`
    - `value_text`
    - `revision`
    - `size_bytes`
    - `created_at`
    - `updated_at`
  - Unique index on `(subject_id, key)`
  - Index on `(subject_id, updated_at)`
  - FTS5 virtual table for text search over extracted searchable text
- **JSON handling:** Store canonical JSON as TEXT. No fake `JSONB` terminology.
- **Search (MVP):**
  - Exact key retrieval is primary.
  - Query retrieval is hybrid: extracted text + SQLite FTS5 ranking.
  - Optional embedding rerank can be added later if a model provider is configured, but MVP must not depend on external embeddings to work.
- **Text extraction:** On `store`, normalize JSON and derive a bounded searchable text representation from string fields and primitive values.
- **Concurrency control:** `store` and `delete` support optional `if_revision`. Without it, the operation is explicit last-write-wins. With it, mismatches return 409.
- **Quota enforcement:**
  - The memory service enforces namespace byte quota, per-document byte quota, and revision constraints.
  - AgentCafe enforces card scope, duration, and action-level authorization.
  - Do not split responsibility ambiguously.
- **MVP hard limits:**
  - Max namespace bytes: default 100 MB
  - Max document bytes: default 256 KB
  - Max semantic retrieve results: 20
  - Max list page size: 200
  - JSON only
  - No binary/blob upload
  - No partial-patch mutation semantics
- **Audit:** Every operation is already covered by the Cafe’s tamper-evident audit chain. The memory service may keep its own internal logs, but the Cafe audit log remains the user-facing source of truth.

### 5.1 Human Namespace Isolation (mandatory)

The memory backend must never see human identity directly.

AgentCafe injects a stable opaque subject identifier for the authorized human namespace into backend calls. That identifier is meaningful only inside AgentCafe and is sufficient for namespace partitioning inside the memory service.

Requirements:
- No email, username, raw human ID, or other human-readable identifier may be sent to the memory backend.
- The mapping from human account to opaque subject identifier must be deterministic and stable for the same namespace.
- The backend stores and retrieves only by this opaque subject identifier.
- This contract must be integration-tested, because any drift in subject mapping can strand or cross-wire user memory.

## 6. Human Dashboard View (in the Tab)

```text
Alice's Tab ☕
├── Human Memory              [card added March 8]
│   ├── Included: store, retrieve, list
│   ├── Excluded: delete (always asks)
│   ├── Used: 2.4 MB / 100 MB
│   ├── Keys: 17
│   ├── Top prefixes: travel/, research/, projects/
│   ├── Last write: 3 hours ago
│   ├── Duration: 90 days (expires June 6)
│   ├── First-use confirmation: ON
│   └── Activity: 12 stores, 34 retrieves, 5 lists this month
```

One-click “View memory” expands to:
- Search by key/prefix
- Paginated key list with size, revision, and updated time
- Exact document view by key
- One-click revoke card
- Per-action delete approval history

Full namespace export and human-initiated full delete remain later-phase additions, not implied MVP promises.

## 7. Security & Privacy

- All access is gated by Passport V2 and Company Card / consent policy enforcement.
- Backends never receive the human’s identity; the memory backend receives only an opaque Cafe-injected subject identifier.
- The memory service is private by default. There is no unauthenticated browsing, no public sharing links, and no cross-human access path.
- Reads are private actions, not public reads.
- `delete` is high risk and should remain punch-through consent in MVP.
- List/search responses are bounded and metadata-first to reduce mass exfiltration and token blowups.
- Opaque subject IDs, backend auth injection, and full proxying are mandatory. Agents never receive backend URLs, backend headers, or internal paths.
- The service is content-neutral at the application layer. It does not inspect content for relevance, quality, or “appropriateness” as part of memory behavior.

## 8. Future Extensions (additive only)

- Blob support (`store_blob`, `retrieve_blob`) behind a new ADR
- Version history / prior-revision restore
- TTL / retention policies per key prefix
- Structured collections or labels
- Embedding rerank as an optional enhancement
- Human export / full namespace deletion tools
- Agent-to-agent messaging built on top of the same human-owned store

Any extension that changes the Menu contract or action metadata requires an ADR under the additive schema policy.

## 9. Implementation Plan (2–3 weeks)

1. Build the memory service as a separate FastAPI repo with SQLite, exact-key operations, FTS5-backed search, revisioning, quotas, and tests.
2. Define the service spec and onboard it through the existing Company Onboarding Wizard. Do not hardwire it into the Cafe codebase.
3. Publish as `agentcafe-memory` and let it flow through the normal Menu/policy pipeline.
4. Exercise the full Company Card + consent flow against this real service.
5. Use real-agent beta traffic on Human Memory to validate the authorization primitive and bootstrap future service onboarding.
6. Ship MCP adapter after Company Cards + Human Memory, not before.

## 10. Risks & Mitigations (adversarial)

- **Risk: ambiguous auth model for reads leads to a private-data leak.**  
  **Mitigation:** All actions on Human Memory require human authorization. “Low risk” here means lower ceiling and lighter consent treatment, not public Tier-1 access.

- **Risk: flat keyspace becomes a collision farm across agents and workflows.**  
  **Mitigation:** Enforce key pattern rules, support prefix-based organization, and document prefix conventions clearly.

- **Risk: agents overwrite each other’s memory silently.**  
  **Mitigation:** Revision numbers on every write, optional `if_revision`, 409 on mismatch.

- **Risk: `retrieve(query=...)` becomes an unbounded dump endpoint.**  
  **Mitigation:** Limit results, return ranked summaries for query mode, exact values only for exact-key mode.

- **Risk: `list` becomes an exfiltration primitive.**  
  **Mitigation:** Metadata-only list responses, pagination, strict page limits, and human-visible audit trail.

- **Risk: storage quotas drift from Company Card constraints.**  
  **Mitigation:** Service enforces bytes and document sizes; Cafe enforces authorization and duration. Do not split responsibility ambiguously.

- **Risk: backend sees or reconstructs human identity.**  
  **Mitigation:** Use opaque subject IDs only; no email, no username, no raw human account identifier in backend requests.

- **Risk: semantic search quality is mediocre if embeddings are deferred.**  
  **Mitigation:** Accept that MVP query retrieval is “good enough” text-backed retrieval, not magical recall. Exact key retrieval remains the primary reliable path.

- **Risk: humans read “memory” as an agent-owned black box.**  
  **Mitigation:** Position it consistently as human-owned memory for agents in UI and consent copy.

- **Risk: the service bypasses the platform by being “special.”**  
  **Mitigation:** Separate repo, standard wizard onboarding, normal proxy path, normal policy enforcement. It must prove the platform, not cheat around it.

3. **New risks & mitigations**
- **Opaque subject mapping drift:** If AgentCafe changes how it generates or injects the subject identifier, the backend can strand or cross-wire namespaces.  
  **Mitigation:** Make subject-ID generation deterministic and versioned; add integration tests that verify stable routing for the same human across requests.

- **Consent-text trust failure:** If the UI says “memory” in vague language, humans will not understand that private research notes, project state, and possibly sensitive working data may be stored there.  
  **Mitigation:** Use plain-language consent text with included actions, excluded actions, quota, duration, and delete behavior spelled out.

- **Search-result overconfidence by the agent:** Agents may treat ranked search hits as authoritative state even when relevance is weak.  
  **Mitigation:** Return scores, keys, revisions, and snippets in query mode; do not pretend fuzzy search is exact retrieval.

- **Prefix squatting inside a human namespace:** One agent can start writing under another workflow’s prefix and create chaos.  
  **Mitigation:** Prefix conventions in docs now; future extension could add policy-bounded allowed prefixes if real usage demands it.

- **Operational invisibility:** This service is supposed to bootstrap recurring traffic, but weak observability will hide real failure patterns.  
  **Mitigation:** Instrument per-action counts, storage growth, conflict rate, search/list truncation rate, and latency before beta.

- **Deletion regret:** High-risk delete plus no version history means one approved mistake can destroy useful state.  
  **Mitigation:** Keep delete punch-through in MVP and strongly consider soft-delete or version history immediately after launch if real usage appears.

4. **Implementation readiness**

This version is ready for coding, with one caveat: lock the exact opaque-subject contract and the query-mode response shape before implementation starts so the backend and proxy do not diverge.
"""

path = Path("/mnt/data/human-memory-guiding-design-doc-final.md")
path.write_text(content, encoding="utf-8")
print(f"Wrote {path}")


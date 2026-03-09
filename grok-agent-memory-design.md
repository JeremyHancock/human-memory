# Human Memory Service — Guiding Design Doc

**First Real Service for AgentCafe**

**Phase 8.2 (post-Company Cards, before MCP Adapter)**

**Date:** March 8, 2026  
**Owner:** Jeremy  
**Status:** Adversarially revised — fully aligned to briefing §§8.3/8.2.2/9.5 + ADRs 009/023/024/027/028/029 — ready for coding

## 1. Vision & Strategic Purpose (refined)

Human Memory is the Cafe’s first real, production-grade service.

It provides **human-owned persistent state** for autonomous agents — a neutral key-value + document store that survives across sessions, across agents, across LLM providers, and across machines.

**Why this service first** (locked consensus from Grok/Claude/ChatGPT reviews):
- Every autonomous agent dies without memory. Today they lose everything when the context window ends or the process is killed.
- It is the only service genuinely missing from the open web and from local device storage.
- It demonstrates the full Passport V2 + Company Cards flow in the most natural way possible.
- It creates recurring agent traffic and turns every agent into a natural upsell surface for other Cafe services.
- Zero third-party dependencies — we build and host it ourselves.

This is infrastructure that lets ephemeral agents hand real workflow state to their future selves or to other agents, under explicit, revocable human control. (Reframed per briefing §9.5: “human-owned memory for agents”.)

## 2. Core Principles (locked)

1. **Human-owned, never agent-owned.** Every namespace belongs to a human account. Agents get access only via a Company Card (or per-action consent fallback).
2. **JSON-first, additive forever.** MVP supports JSON documents only. Future binary/file support is additive via Menu extension (ADR-009).
3. **Cafe proxy everything.** All reads/writes go through the existing `/cafe/order` path, double validation, audit chain, rate limits, and risk-tier ceilings.
4. **Private data requires human authorization.** Even low-risk retrieve/list actions operate on private human-scoped data and are never Tier-1 self-service.
5. **We stay out of content decisions.** The human card policy is the only gate. We do not curate, filter, or moderate stored data.

## 3. Menu Definition (exact JSON — service-authored candidate, published through the wizard)

This is the target definition the memory service will submit through the Company Onboarding Wizard. It is **not** hand-edited into the core Cafe repo. The wizard publishes the final entry (dogfooding Phase 8.2).

```json
{
  "service_id": "agentcafe-memory",
  "name": "Human Memory",
  "category": "memory",
  "capability_tags": ["persistent-state", "cross-session", "semantic-retrieval", "agent-handoff", "human-owned-memory"],
  "description": "Human-owned persistent JSON memory for agents. Store, retrieve, search, list, and delete structured state under explicit human authorization.",
  "actions": [
    {
      "action_id": "store",
      "description": "Create or replace a JSON document at an exact key in the human's memory namespace.",
      "example_response": { "status": "stored", "key": "travel/miami-trip-2026/notes", "revision": 4, "size_bytes": 1248 },
      "cost": { "human_authorization_required": true, "limits": { "rate_limit": "60/minute" } },
      "required_inputs": [
        { "name": "key", "type": "string", "description": "Exact key. Must match ^[a-z0-9][a-z0-9/_-]{2,127}$ and should use prefixes (e.g. 'travel/')." },
        { "name": "value", "type": "object", "description": "JSON document to store." },
        { "name": "if_revision", "type": "integer", "description": "Optional optimistic concurrency check." }
      ],
      "risk_tier": "medium",
      "human_identifier_field": null,
      "constraints_schema": {
        "type": "object",
        "properties": {
          "max_namespace_bytes": { "type": "integer", "minimum": 10485760 },
          "max_document_bytes": { "type": "integer", "minimum": 1024 }
        }
      },
      "account_linking_required": false,
      "self_only": true
    },
    {
      "action_id": "retrieve",
      "description": "Retrieve by exact key OR semantic query. Exactly one of key or query required.",
      "example_response": { "mode": "exact", "found": true, "key": "...", "revision": 4, "value": {...} },
      "cost": { "human_authorization_required": true, "limits": { "rate_limit": "120/minute" } },
      "required_inputs": [
        { "name": "key", "type": "string", "description": "Exact key (omit if using query)." },
        { "name": "query", "type": "string", "description": "Natural-language semantic query (omit if using key)." },
        { "name": "limit", "type": "integer", "description": "Max results for query mode. Default 5, max 20." }
      ],
      "risk_tier": "low",
      "human_identifier_field": null,
      "constraints_schema": null,
      "account_linking_required": false,
      "self_only": true
    },
    {
      "action_id": "list",
      "description": "List keys with optional prefix filter and pagination.",
      "example_response": { "keys": [{ "key": "...", "revision": 4, "size_bytes": 1248, "updated_at": "..." }], "next_cursor": null },
      "cost": { "human_authorization_required": true, "limits": { "rate_limit": "120/minute" } },
      "required_inputs": [
        { "name": "prefix", "type": "string", "description": "Optional prefix filter." },
        { "name": "limit", "type": "integer", "description": "Default 50, max 200." },
        { "name": "cursor", "type": "string", "description": "Pagination cursor." }
      ],
      "risk_tier": "low",
      "human_identifier_field": null,
      "constraints_schema": null,
      "account_linking_required": false,
      "self_only": true
    },
    {
      "action_id": "delete",
      "description": "Delete a document by exact key.",
      "example_response": { "status": "deleted", "key": "...", "deleted_revision": 4 },
      "cost": { "human_authorization_required": true, "limits": { "rate_limit": "10/minute" } },
      "required_inputs": [
        { "name": "key", "type": "string" },
        { "name": "if_revision", "type": "integer", "description": "Optional concurrency check." }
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

## 4. Consent & Authorization Flow (uses existing primitives)

- **No card:** Standard per-action Tier-2 consent.
- **Preferred:** Human adds "Human Memory" card once. Low/medium actions auto-approve within constraints; delete remains punch-through per risk-tier override (ADR-028).
- **First-use confirmation:** Lightweight prompt on first real action under new card.
- **Consent text example** (Cafe-authored):

> "Your agent wants access to Human Memory under your AgentCafe account. This lets it remember research, hand off work, and continue across sessions.
> Included: store, retrieve, list
> Excluded: delete (always asks)
> Namespace limit: 100 MB
> Max document: 256 KB
> Duration: 90 days (you choose)
> First-use confirmation: ON
> Revoke anytime in your Tab."

## 5. Storage & Technical Implementation

- **Backend:** Separate FastAPI repo, same stack/Docker pattern as Cafe. Onboarded via wizard.
- **Database:** SQLite table `memory_entries` with `opaque_subject_token`, `key`, `value_json` (TEXT), `value_text` (for FTS5), `revision`, `size_bytes`, timestamps. Unique index on `(opaque_subject_token, key)`.
- **Search (MVP):** Exact key + FTS5 text search (extracted from JSON strings on store). No external embeddings or vss.
- **Human scoping:** Cafe proxy injects `opaque_subject_token` (HMAC-derived, non-reversible) on every order. Backend never sees human identity.
- **Concurrency:** `if_revision` optional on store/delete; mismatch → 409.
- **Quotas:** Service enforces per-namespace and per-document byte limits; Cafe card enforces auth/duration.
- **MVP hard limits:** 100 MB namespace, 256 KB/doc, max 20 query results, max 200 list page.
- **Audit:** Fully covered by Cafe tamper-evident chain.

## 6. Human Dashboard View (in the Tab)

```text
Alice's Tab ☕
├── Human Memory             [card added March 8]
│   ├── Used: 2.4 MB / 100 MB
│   ├── Keys: 17
│   ├── Top prefixes: travel/, research/
│   ├── Last write: 3 hours ago
│   ├── Duration: 90 days
│   ├── First-use confirmation: ON
│   └── Activity: 12 stores, 34 retrieves this month
```

One-click "View keys" expands to searchable/paginated list with revision, size, and export/delete controls (soft-delete MVP).

## 7. Security & Privacy (aligned with threat model v1.4)

- All access gated by Passport V2 + card policy.
- Backends receive only `opaque_subject_token`.
- Content-neutral at service layer.
- Reads are private actions (not Tier-1).
- Delete remains high-risk punch-through.

## 8. Future Extensions (additive only)

- Blob support, version history, TTL, structured collections, full export/delete UI, agent-to-agent messaging.
- All require new Menu action + ADR.

## 9. Implementation Plan (2–3 weeks)

1. Build separate FastAPI repo (reuse Cafe patterns).
2. Onboard via wizard (dogfood Company Cards + quarantine).
3. Publish as `agentcafe-memory`.
4. Exercise full flow with real-agent beta.
5. Ship MCP adapter after this service.

## 10. Risks & Mitigations (adversarial)

- **Humans see "another cloud storage"** → position as "human-owned memory for your agents" + instant revocation + audit.
- **Storage costs explode** → per-human quotas + billing later.
- **Agents store garbage** → humans control card; no service moderation.
- **Namespace collisions** → enforced key pattern + prefix conventions.
- **Data stomping** → revision/`if_revision`.
- **Exfiltration via list/retrieve** → strict pagination + bounds + metadata-first.
- **Backend identity leakage** → `opaque_subject_token` only.
- **Semantic search quality** → FTS5 MVP; embeddings optional later.

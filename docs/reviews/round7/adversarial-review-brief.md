# Human Memory — Adversarial Review Brief

**Date:** March 9, 2026
**From:** Jeremy
**To:** Grok, ChatGPT
**Purpose:** Full project briefing + request for adversarial review (Round 7)

---

## Your Role

You are a **beneficial adversary**. Your job is to stress-test this design — find blindspots, oversimplifications, unstated assumptions, logical gaps, and anything that will break when it hits reality. We've been through 6 rounds of review already (you were both involved in Rounds 1–5). This brief reflects the current state after significant architectural changes.

We want you to:

1. **Challenge the architecture** — Does the three-layer model hold? Are the responsibility boundaries clean? Is the independence claim real?
2. **Attack the UX flows** — Walk through each scenario as a hostile agent, a confused human, a compromised broker, and a well-meaning-but-dumb agent. Where do they break?
3. **Find unstated assumptions** — What are we taking for granted that we shouldn't be?
4. **Evaluate the gaps** — We've identified 7 gaps and 18 open questions. Are these the right gaps? Are we missing bigger ones?
5. **Push on the AgentCafe integration** — This is the first real service to onboard through AgentCafe. Does the integration model actually work?
6. **Be specific** — "This might be a problem" is less useful than "Step 1c.4 assumes X, but in practice Y happens because Z."

You do not need to agree with each other. Independent analysis is more valuable than consensus.

---

## What Is Human Memory?

Human Memory is a standalone service that gives AI agents **durable, human-owned persistent state.**

It survives across sessions, across agents, across platforms, and across time — while remaining under explicit human control. Any agent, on any platform, authorized by a human, can store and retrieve structured workflow artifacts in that human's namespace.

**It is:** A key-value store for JSON documents, with namespaces, auth, quotas, revision semantics, and a human dashboard.

**It is not:** Chat history, a notes app, a vector store, agent session state, a search engine, or an agent orchestrator.

### What Human Memory Is Not Responsible For

- It does not decide which memories are relevant to a task.
- It does not inject memory into agent prompts or context windows.
- It does not discover or authenticate humans.
- It does not orchestrate agents or manage agent lifecycles.
- It does not guarantee that agents use memory well.
- It does not moderate, curate, or interpret stored content.

Human Memory is infrastructure. It stores what agents write, returns what agents ask for, and gives humans the controls.

---

## What Is AgentCafe?

AgentCafe is a separate project — an **API Gateway for AI agents**. It is a service that agents call, not a platform that spawns or manages agents. It is live at agentcafe.io.

Key facts about AgentCafe (relevant to this review):

- **Services register voluntarily** through a Company Onboarding Wizard (upload OpenAPI spec → review → policy → publish). Human Memory will be the first real service to onboard this way.
- **Agents browse a semantic Menu** (`GET /cafe/menu`) — no HTTP methods, no paths, just service descriptions, actions, required inputs, and cost metadata.
- **Agents order through the Cafe** (`POST /cafe/order`) — AgentCafe is a full proxy. Agents never see backend URLs or credentials.
- **Two-tier Passport system:**
  - **Tier-1 (read-only):** Agent self-requests via `POST /passport/register`. No human involved. Can browse the Menu.
  - **Tier-2 (write-scope):** Requires human consent. Agent initiates consent → human approves on a Cafe-branded page (with passkey assertion) → agent exchanges for a short-lived JWT.
- **Tier-2 tokens are short-lived** (5–60 minutes depending on risk tier: low=60m, medium=15m, high=5m, critical=single-use).
- **Company Cards:** Standing pre-approvals with budget, scope, and duration constraints. Human approves once → agent can get Tier-2 tokens without re-prompting (after first-use confirmation).
- **Human accounts on AgentCafe** use email + password with WebAuthn passkeys. Passkey required for consent approval.
- **Double validation on every order:** Human Passport + Company Policy.
- **Tamper-evident audit logging** (SHA-256 hash chain).
- **Agents are ephemeral.** They have no built-in knowledge of AgentCafe. Whoever creates the agent (human, parent agent, platform) must include AgentCafe's URL and instructions in the agent's prompt or tool configuration.

AgentCafe is the **first broker** for Human Memory, not the only possible one. The architecture must support multiple brokers and direct access without any broker.

---

## Architecture: Three Layers

| Layer | Role | Owner |
|-------|------|-------|
| **Discovery (e.g., MCP, AgentCafe Menu)** | Tells the agent what tools exist and how to call them | Open protocol / platform |
| **Authorization broker (e.g., AgentCafe)** | Identifies the human, collects consent, issues scoped tokens | Platform |
| **Storage service (Human Memory)** | Stores, retrieves, validates tokens, enforces quotas, provides dashboard | This service |

**Independence principle:** Human Memory accepts tokens from any authorized issuer — including tokens the human creates directly (PATs). AgentCafe is the first broker. Another platform could become a second. A human with a PAT needs no broker at all.

### Guarantee Split

**Human Memory guarantees:**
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

**Authorization broker guarantees (NOT the service):**
- Human authentication (physical-world identity verification)
- Consent collection, scoping, and duration
- Token issuance with appropriate claims
- Sub-agent authorization inheritance
- Revocation propagation
- Rate limiting
- Agent orchestration and UX

---

## API Contract

All endpoints require `Authorization: Bearer <token>`. The token contains `namespace_id` — callers never pass it in the request body. All endpoints use POST (private data).

### `POST /memory/store`

```json
{
  "key": "travel/miami-2026/plan",
  "value": { "hotel_candidates": ["Oceanview", "Seabreeze"], "budget": 1500 },
  "if_revision": 3,
  "metadata": { "producer": "travel-planner", "tool": "windsurf-v2" }
}
```

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `key` | string | yes | Must match `^[a-z0-9][a-z0-9/_-]{2,127}$` |
| `value` | object | yes | JSON, max 256 KB after canonicalization |
| `if_revision` | integer | no | Optimistic concurrency. Omit = last-write-wins. |
| `metadata` | object | no | Caller-reported, max 2 KB, primitive values only. Not trusted. |

**Response (200):** `{ "status": "stored", "key": "...", "revision": 4, "size_bytes": 1248 }`

### `POST /memory/retrieve`

Request: `{ "key": "travel/miami-2026/plan" }`

Returns 200 with `found: true/false` (never 404). Includes `value`, `revision`, `size_bytes`, `updated_at`, `metadata`.

### `POST /memory/list`

Request: `{ "prefix": "travel/", "limit": 50, "cursor": null }`

Returns metadata only — **never document values.** Includes `key`, `revision`, `size_bytes`, `updated_at`, `metadata`, `next_cursor`, `total_count`.

### Not in MVP

- **No `/memory/delete` for agents.** Delete is human-only via dashboard. Agents overwrite with sentinel or abandon key.
- **No `/memory/search`.** Agents use exact-key retrieve and prefix-filtered list.

### Error Responses

| Status | Code | When |
|--------|------|------|
| 401 | `unauthorized` | Missing/expired/invalid token |
| 403 | `scope_insufficient` | Token doesn't grant requested operation |
| 409 | `revision_mismatch` | `if_revision` doesn't match current |
| 413 | `quota_exceeded` | Namespace byte quota exceeded (100 MB) |
| 413 | `document_too_large` | Single doc exceeds 256 KB |
| 413 | `document_count_exceeded` | Namespace exceeds 10,000 documents |
| 413 | `metadata_too_large` | Metadata exceeds 2 KB |
| 422 | `invalid_key` | Key doesn't match pattern |
| 422 | `invalid_json` | Invalid JSON or NaN/Infinity |
| 503 | `namespace_frozen` | Migration in progress |

---

## Auth Model: Two Paths

### Path 1: Direct (PAT)

Human creates a Personal Access Token from HM dashboard → pastes it into agent's config. Agent calls HM's REST API directly. No broker involved. Requires an HM account.

### Path 2: Via AgentCafe (broker-mediated)

Agent calls AgentCafe, which proxies to HM. Human authenticates through AgentCafe's consent flow. No HM account required — namespace created on first write.

### Token Format (JWT)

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

- `sub` = opaque namespace_id (HMAC-derived, versioned with `v1:` prefix)
- `iss` = which issuer (HM itself for PATs, broker ID for broker-issued)
- `jti` = unique ID for revocation and audit correlation

### Namespace-ID Derivation

```python
def derive_namespace_id(human_identity_anchor: str, signing_key: bytes) -> str:
    payload = b"\x01" + human_identity_anchor.encode("utf-8")
    digest = hmac.new(signing_key, payload, hashlib.sha256).hexdigest()
    return f"v1:{digest}"
```

Deterministic, stable, non-reversible. If key rotates → migration protocol.

---

## Namespace Isolation

- **One human, one namespace.** Persists across platforms, agents, and time.
- **Storage layer never sees human identity.** Only opaque `namespace_id`. Account layer (dashboard, PATs) knows email — strictly separated from storage.
- **Cross-agent access within a namespace:** Agent A writes `travel/miami-trip`, Agent B (also authorized for Alice) can read it. Agent C (authorized for Bob) cannot. Namespace isolation is absolute.
- **Revocation stops future access.** Data persists but is inaccessible until new authorization. Already-retrieved data cannot be recalled.

### Cross-Platform Identity

The HM account is the natural identity anchor:
- Human signs up for HM account → service derives namespace_id from that account.
- When a broker requests access, human authenticates with HM account during consent → broker gets token scoped to their namespace.
- Second broker → same human → same namespace. Cross-platform continuity.

**Phase 1:** Single broker (AgentCafe). Cross-platform continuity is architecturally supported but not tested with a second broker.

### Namespace Migration Protocol

If an issuer rotates its signing key:

| State | Old namespace | New namespace |
|-------|--------------|---------------|
| `normal` | Reads + writes | Does not exist |
| `frozen-source` | Reads only | Writes rejected |
| `migrating` | Reads only | Writes rejected |
| `cutover-complete` | Frozen (purged later) | Reads + writes |

Writes to new namespace are rejected until migration completes.

---

## UX Flows (Current Working Document)

### Scenario 1: Agent reads/writes memory for an existing human

**1a. Direct access (PAT):**
1. Human starts a conversation with an agent.
2. Agent's system prompt includes bootstrap prompt and PAT.
3. Agent calls `POST /memory/store` or `/memory/retrieve` with `Authorization: Bearer <PAT>`.
4. HM validates, extracts namespace_id, executes.
5. Done.

UX: Invisible after initial setup.

**1b. Via AgentCafe — human already authorized:**

The human previously approved a consent policy or Company Card for HM.

1. Human gives a task to an agent. Agent's prompt/tool config includes AgentCafe's URL and instructions (provided by whoever created the agent).
2. Agent registers with AgentCafe (`POST /passport/register`) → Tier-1 passport.
3. Agent browses Menu (`GET /cafe/menu`) → sees HM with `human_authorization_required: true`.
4. Agent needs Tier-2. Human has active Company Card or consent policy → agent obtains Tier-2 without human interaction.
5. Agent calls `POST /cafe/order` with service_id, action_id, Tier-2 passport, inputs.
6. AgentCafe validates Tier-2, proxies to HM with human's identity claim and trusted service token.
7. HM validates, derives namespace_id, executes.
8. AgentCafe returns result.

UX: Invisible. Standing authorization covers it.

**1c. Via AgentCafe — human has NOT yet authorized:**

1. Human gives a task to an agent (same precondition: agent was told about AgentCafe).
2. Agent registers → Tier-1 passport.
3. Agent browses Menu → sees HM with `human_authorization_required: true`.
4. Agent initiates consent (`POST /consents/initiate` with service_id, action_id, Tier-1 passport).
5. AgentCafe checks: active policy or Card? **No.**
6. Returns `consent_id` and approval URL (`/authorize/{consent_id}`).
7. Agent presents link to human: "I'd like to save this work to your Human Memory. Please approve: [link]"
8. Human opens link → sees consent page with operations, risk tier, duration, limits.
9. Human clicks Approve (with passkey assertion).
10. Agent exchanges approved consent for Tier-2 passport (`POST /consents/exchange`).
11. Agent calls `POST /cafe/order` with Tier-2 passport.
12. AgentCafe validates, proxies to HM with identity claim and trusted service token.
13. HM validates, derives namespace_id, executes.
14. Returns result.

HM never authenticates the human in this path. AgentCafe verified human intent. HM trusts the registered service relationship.

### Scenario 2: Agent writes memory for a NEW human

No HM account, no namespace.

**2a. Via AgentCafe (first time):**
1. Agent discovers HM on Menu (same as 1c steps 1–3).
2. Consent flow (same as 1c steps 4–10) → Tier-2 passport.
3. Agent orders via AgentCafe.
4. HM **creates namespace on first write**, executes.

Human does NOT need an HM account. Namespace is automatic. Total human effort: click Approve.

What human doesn't have: dashboard access (needs HM account + identity link — see Scenario 4).

**2b. Direct (no broker):**
1. Human goes to HM website, creates account (email + magic link).
2. Creates PAT with desired scopes and expiry.
3. Pastes PAT + bootstrap prompt into agent config.
4. Agent uses memory immediately.

### Scenario 3: Human manages their own memories

**3a. View/read:** Dashboard → browse keys by prefix → drill into key → see JSON value, metadata (labeled "reported by caller"), revision, timestamps.

**3b. Delete:** Human finds key → confirms deletion → key deleted, audit logged.

**3c. Revoke platform access:** Sees authorized platforms → clicks Revoke → platform's access immediately stopped, data persists.

**3d. Create/manage PATs:** Create with selected scopes and expiry → token displayed once → paste into agent config → can revoke later.

**3e. Write/edit directly:** **Undecided.** Control plane only, or also an editor?

### Scenario 4: Human links dashboard to broker-created namespace

**4a.** Identity mapping defined during HM's company onboarding with AgentCafe.
**4b.** If human's HM account email matches AgentCafe email → auto-linked. If not → manual linking needed.
**4c.** Human creates HM account with same email → sees their data immediately.

---

## Storage & Technical Design

### Database (SQLite WAL, MVP)

```sql
-- Core storage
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

-- Namespace management
CREATE TABLE namespace_status (
    namespace_id TEXT PRIMARY KEY,
    writable INTEGER NOT NULL DEFAULT 1,
    migration_state TEXT NOT NULL DEFAULT 'normal',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Audit (never values)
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

-- Token revocation
CREATE TABLE revoked_tokens (
    jti TEXT PRIMARY KEY,
    revoked_at TEXT NOT NULL DEFAULT (datetime('now')),
    expires_at TEXT NOT NULL
);
```

### JSON Canonicalization

On every store: parse → re-serialize with `json.dumps(value, separators=(',',':'), sort_keys=True, ensure_ascii=False, allow_nan=False)` → reject NaN/±Infinity → store canonical bytes → return canonical value on retrieve.

### Quotas

| Limit | Value |
|-------|-------|
| Max namespace bytes | 100 MB |
| Max documents per namespace | 10,000 |
| Max document bytes | 256 KB |
| Max metadata bytes | 2 KB |
| Max list page size | 200 |
| Format | JSON only |

### Durability

- RPO ≤ 1 hour. WAL archived every 5 minutes.
- RTO ≤ 4 hours. Tested restore procedure.
- Daily full snapshots + continuous WAL shipping.
- Consent text includes durability disclaimer.
- Long-term path: PostgreSQL with replication.

---

## Key Strategy

Without search, **key naming is central to discoverability.** Agents find data through exact keys and prefix-filtered `list`.

**Recommended:** `{category}/{project}/{artifact}` — small, purpose-specific documents. Manifest/index keys for grouping:
```
workflow/miami-2026/index       ← manifest listing steps
workflow/miami-2026/step-001    ← individual step
workflow/miami-2026/step-002
```

**Anti-patterns:** One giant document per workflow. Opaque keys like `doc-7f3a2b`. Base64-encoded binary.

**Self-briefing pattern:** New agent's first move = `list` with no prefix → `list` with relevant prefixes → `retrieve` specific keys. The stored artifacts *are* the continuity.

---

## Consent Model

- Token validated on every request. No "trust the caller."
- Scopes: `memory:store`, `memory:retrieve`, `memory:list`.
- Revocation: `jti` added to revocation list → all subsequent requests rejected (401). Data persists. Already-retrieved data cannot be recalled.
- Required consent text elements: operations authorized, delete is human-only, namespace storage limit, max document size, authorization duration, how to revoke, revocation limitation, durability disclaimer.

---

## Risks Already Identified

| # | Risk | Severity | Mitigation |
|---|------|----------|------------|
| 1 | Token compromise | High | Short-lived tokens, revocation list, audit, human can revoke via dashboard |
| 2 | Broker compromise | High | Per-broker issuer isolation. Blast radius bounded per-broker, not per-namespace |
| 3 | Key collisions across agents | Medium | Key pattern rules, prefix conventions, manifest pattern |
| 4 | Silent overwrites | Medium | Revision numbers + `if_revision` + 409 |
| 5 | `list` as exfiltration vector | Medium | Metadata-only, pagination, page limits, audit |
| 6 | Identity reconstruction from namespace | High | Opaque HMAC IDs, integration-tested |
| 7 | Namespace mapping drift | High | Deterministic + versioned derivation, migration state machine |
| 8 | Humans misunderstand "memory" | Medium | Dashboard day-1, consent text says "your memory" |
| 9 | Storage cost explosion | Medium | 100 MB + 10K docs + 256 KB per doc + JSON only |
| 10 | Tiny-document flooding | Medium | 10,000 document count limit |
| 11 | Data loss (SQLite single-instance) | High | WAL archiving, snapshots, tested restore, beta language |
| 12 | GDPR / data residency | Medium | Single-region MVP, consent text notes location |
| 13 | Prefix squatting | Low | Conventions in docs. Future: policy-bounded prefixes |

---

## Decisions Already Locked

These have been through adversarial review and are stable. Challenge them only if you find a genuine flaw.

### Technical Decisions (Rounds 1–3)
- Delete removed from agent API (human/admin-only)
- Search deferred (exact-key + prefix list only)
- List risk level = Medium (keys are sensitive metadata)
- RPO ≤ 1 hour (WAL archiving, not just daily snapshots)
- 10,000 document count limit per namespace
- `metadata` field: optional, 2 KB, caller-reported, not trusted
- `total_count` in list response
- Migration state machine (normal → frozen → migrating → complete)
- Dashboard ships day-1
- Guarantee split (service vs. broker responsibilities)
- JSON canonicalization on ingest
- Durability language: "beta-grade durable storage"

### Architectural Decisions (Round 4 — Independence Reframe)
- Service fully independent of any platform
- Three-layer architecture (discovery + broker + storage)
- Token-validated consent on every request
- Namespace from token, not request body
- Foundational design doc, not MVP-only spec

### Round 5 Refinements
- Direct PAT access alongside broker tokens
- Lightweight account system (email + magic link)
- MCP = capability discovery only (not operational judgment)
- Cross-platform identity softened to design aim, not hard requirement
- Account/storage layer separation (account knows email; storage sees only opaque namespace_id)

---

## Stated Gaps (7)

These are known holes in the design. We know they exist but haven't resolved them.

| # | Gap | Where | Notes |
|---|-----|-------|-------|
| 1 | **Consent screen content/ownership** | 1c.8 | HM's design doc defines required consent text. How does it get into AgentCafe's consent page? General onboarding wizard concern. |
| 2 | **Revocation mechanism for proxied requests** | 3c | For PATs, revocation = jti blacklist. For broker-proxied requests, how does HM reject requests when a human revokes a platform via dashboard? Depends on trusted service token design. |
| 3 | **PAT scope granularity and TTL constraints** | 3d | Can a human create store-only? Read-only? Max TTL? Not defined. |
| 4 | **Human write/edit from dashboard** | 3e | Is the dashboard a control plane only, or also an editor? |
| 5 | **Identity mapping in onboarding wizard** | 4a | Company tells AgentCafe how to match its users to HM namespaces. Not yet part of the wizard design. |
| 6 | **Manual namespace linking** | 4b | Fallback when email-based auto-linking fails. |
| 7 | **Trusted service token format** | 1b.6, 1c.12, 2a.5 | What does the token AgentCafe sends to HM's backend look like? How does it carry the human identifier? |

---

## Open Questions (18)

These are unresolved design questions from the v2 doc.

### Identity & Accounts
- **OQ-1:** Is email + magic link sufficient for account creation, or do we need passkey/WebAuthn from day 1?
- **OQ-2:** Can a broker trigger HM account creation as part of consent, or must the human create one independently?
- **OQ-3:** Account recovery if human loses email access?

### Cross-Platform Identity
- **OQ-4:** Does the account-as-identity-anchor model work for all broker types?
- **OQ-5:** How do we merge namespaces if two brokers onboard the same human independently?

### Token & Auth
- **OQ-6:** Exact PAT scopes and constraints?
- **OQ-7:** Should PATs and broker tokens share JWT format, or should PATs be simpler (opaque keys + DB lookup)?
- **OQ-8:** Token revocation table scaling with short-lived tokens?

### MCP & Discovery
- **OQ-9:** Exact MCP tool schema format validated against real spec?
- **OQ-10:** Is `/mcp/discover` Phase 1 or Phase 2?

### Storage & Operations
- **OQ-11:** List sort order (by `updated_at`? by key name?)?
- **OQ-12:** Cursor format for pagination?
- **OQ-13:** SQLite → PostgreSQL migration path?

### Dashboard
- **OQ-14:** Dashboard tech stack?
- **OQ-15:** Dashboard authentication (same magic link? session cookies?)?

### Operational
- **OQ-16:** Observability stack?
- **OQ-17:** WAL archiving destination and restore procedure?
- **OQ-18:** Deployment target (VPS? container? cloud function?)?

---

## Design History (For Context)

This project started with three independent design inputs from ChatGPT, Claude, and Grok, which were synthesized into a unified v1 design. It then went through:

- **Rounds 1–3:** Adversarial review by ChatGPT and Grok. Produced 12 locked decisions (delete removed from agent API, search deferred, list risk upgraded, RPO tightened, document count limit, metadata field, migration state machine, etc.).
- **Round 4:** Jeremy proposed an independence reframe — Human Memory must work without any platform. Account system, PATs, and dashboard became first-class. Accepted unanimously.
- **Round 5:** ChatGPT and Grok refined the independence model. PATs, lightweight accounts, MCP scope, account/storage separation, cross-platform identity softening.
- **Round 6:** Architectural reframe — AgentCafe is an API Gateway, not an agent orchestrator. HM is a backend service behind it. HM registers through the company onboarding wizard. No HM account required for broker-mediated access. Produced the UX flows document with 7 stated gaps.

The v2 design doc is now **superseded, pending v3.** The UX flows document is the current working document. This brief represents the current state.

---

## What We Want From You (Specifically)

### On the Architecture
- Is the "HM trusts the registered service relationship" model sound? When AgentCafe proxies a request with a "trusted service token" and a human identity claim, HM believes it. What could go wrong?
- The independence principle says HM works without any broker. But the broker-mediated path creates namespaces without an HM account. How does this interact with the identity anchor model? Is there a contradiction?
- The consent model says the service validates tokens on every request. But in the broker path, HM doesn't issue the token — AgentCafe does (effectively). What exactly is HM validating?

### On the UX Flows
- Walk through Scenario 1c as a hostile agent. Where can it manipulate the flow?
- Scenario 1b step 4 says the agent "obtains a Tier-2 passport without human interaction." What is the exact mechanism? We handwaved this.
- Scenario 2a creates a namespace on first write with no HM account. The human can't manage their data until they create an account (Scenario 4). Is this gap acceptable? Could a human accumulate significant data with no way to view or delete it?
- Is the "agent presents link to human" step (1c.7) realistic? In what contexts can an agent present a clickable link? What happens in voice interfaces, embedded agents, or headless workflows?

### On the Gaps
- Gap 7 (trusted service token format) feels like it might be the most important unresolved design question. Is it?
- Gap 2 (revocation for proxied requests) — is this actually hard, or does it fall out naturally from the trusted service token design?
- Are there gaps we haven't identified?

### On the Integration
- Human Memory is the first real service to onboard through AgentCafe's Company Onboarding Wizard. The wizard was designed for third-party companies with existing APIs. HM is a first-party service with no existing API (it's being built). Does the onboarding model still work?
- AgentCafe's Menu format includes `required_inputs` with `name`, `description`, `example`. For HM's `store` action, the inputs are `key`, `value`, `if_revision`, `metadata`. But `value` is arbitrary JSON. How does the Menu represent "any valid JSON object" as a required input?
- The consent flow uses passkey assertion. What happens if the human hasn't set up a passkey on AgentCafe? (AgentCafe has a grace period migration from passwords to passkeys.)

### On Things We Might Be Wrong About
- Is "no search" really viable? Agents using only exact keys and prefix-filtered list — does this work in practice for a namespace with thousands of documents?
- Is 256 KB per document too small? Too large?
- Is the "one human, one namespace" model correct? Or should there be sub-namespaces, projects, or workspaces?
- Is JSON-only the right call? Should we support plain text?
- Are we underestimating the "key naming is everything" problem? If agents name keys poorly, the whole system degrades.

---

## Phasing (For Reference)

**Phase 1: Core Service + First Broker** — Account system, PATs, store/retrieve/list, quotas, revisions, canonicalization, audit, token validation, revocation, issuer registration, admin endpoints, dashboard, MCP schemas, bootstrap prompt, WAL archiving, observability, AgentCafe integration.

**Phase 2: Multi-Broker + Identity** — Second broker, cross-platform identity anchor, self-service broker registration, MCP server, briefing endpoint.

**Phase 3: Richer Capabilities** — Search, agent-facing delete, version history, blob support, TTL policies, namespace export/import.

**Phase 4: Scale** — PostgreSQL migration, multi-region, enterprise SSO.

---

**End of brief. Go break things.**

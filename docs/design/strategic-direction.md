# Human Memory — Strategic Direction

**Date:** March 14, 2026
**From:** Jeremy (via Cascade review of full doc corpus)
**Purpose:** Unblock the HM team with clear priorities, resolved open questions, and a build order. This is not a new design — it consolidates Rounds 8+9 decisions into actionable guidance.

---

## Status of Existing Docs

| Document | Status | Use |
|----------|--------|-----|
| `human-memory-service-design-v2.md` | **Build from this.** §6 (API), §8 (Storage), §9 (Key Strategy) are the spec. | Primary reference for implementation |
| `human-memory-ux-flows.md` | Pending rewrite (D3/D4/D5 changes). Use for flow understanding, not implementation detail. | Secondary reference |
| `reviews/round8/round8-synthesis.md` | **Locked.** 6 decisions, unanimous. | Decision record |
| `reviews/round9/round9-d1-synthesis.md` | **Locked.** Supersedes Round 8 D1. Eliminates D2, D4, D6. | Decision record |
| `human-memory-service-design-v1*.md` | Archived. Do not reference. | — |
| `human-memory-independence-proposal.md` | Historical. The independence principle is now embedded in the design. | — |

**Do not write v3 of the design doc.** The v2 + Round 8 synthesis + Round 9 synthesis ARE the design. Start building.

---

## Build Order

### Phase 1: Standalone Service (no broker integration)

Build HM as a fully working service with the **direct PAT path only**. No AgentCafe, no broker tokens, no proxy integration. A human creates an account, generates a PAT, gives it to an agent, and the agent has durable cross-session memory.

**This is the product.** Everything else is distribution.

#### 1.1 Core API (v2 §6 is the spec)

- `POST /memory/store` — create or replace a JSON document at a key
- `POST /memory/retrieve` — retrieve a document by exact key (200 with `found: false`, never 404)
- `POST /memory/list` — list keys by prefix, cursor-based pagination, metadata only

All endpoints require `Authorization: Bearer <PAT>`. Token contains `namespace_id` and `scopes`.

#### 1.2 Storage Layer (v2 §8)

- SQLite WAL mode, own database file
- Schema from v2 §8.2 (`memory_entries`, `namespace_status`, `audit_log`, `revoked_tokens`)
- JSON canonicalization on every store (`sort_keys=True, separators=(',',':'), ensure_ascii=False, allow_nan=False`)
- Revision semantics: monotonic increment, optional `if_revision` → 409 on mismatch
- Quota enforcement: 100 MB namespace, 256 KB document, 10,000 documents, 2 KB metadata
- Key validation: `^[a-z0-9][a-z0-9/_-]{2,127}$`

#### 1.3 Account System

- Email + magic link (no passwords)
- Session cookies for dashboard auth
- Accounts table: `id` (UUID, prefixed `hm_`), `email`, `namespace_id`, `created_at`
- One account = one namespace. `namespace_id` derived at account creation.

#### 1.4 Personal Access Tokens

- Self-issued JWTs. `iss: "human-memory"`, `sub: <namespace_id>`, `scopes`, `exp`, `iat`, `jti`
- Available scopes: `memory:store`, `memory:retrieve`, `memory:list` (any combination)
- Max TTL: 365 days
- Displayed once at creation (not stored in plaintext)
- Revocable via dashboard (jti added to `revoked_tokens`)
- Revoked entries pruned after `expires_at`

#### 1.5 Dashboard (Jinja2 server-rendered, same FastAPI backend)

- Namespace overview: usage stats, active PATs, recent activity
- Browse keys by prefix (paginated, filterable)
- View full document + caller-reported metadata (labeled "reported by caller")
- Delete any key (human-only, not in agent API)
- Create / revoke PATs
- Audit trail: which operations, when, by which token

#### 1.6 Audit Logging

- Every operation logged: `issuer_id`, `operation`, `namespace_id`, `key`, `size_bytes`, `timestamp`, `result`, `token_jti`
- Never the stored value itself
- Immutable. Human can view full history via dashboard.

#### 1.7 Rate Limiting

- Per-namespace, enforced in middleware
- Defaults: 60 stores/min, 120 retrieves/min, 120 lists/min
- Returns 429 with `Retry-After` header

#### 1.8 Bootstrap Prompt

Ship Appendix D from v2 as a copy-pasteable prompt block. This is the onboarding UX for direct access.

#### 1.9 Tech Stack

- **Framework:** FastAPI (Python 3.12)
- **Database:** SQLite WAL mode
- **Dashboard:** Jinja2 server-rendered templates
- **Auth:** Self-issued JWTs (PyJWT + `cryptography` for RS256)
- **Deployment:** Single container (Docker). VPS or cloud run.
- **Observability:** Structured logging to stdout. Key SLIs: p99 latency, error rate, storage growth per namespace.

---

### Phase 2: Broker Integration (AgentCafe as first broker)

After standalone HM works end-to-end, integrate with AgentCafe. This tests whether an existing service can bolt on broker support without redesigning its API.

- Register AgentCafe as an authorized issuer
- Implement integration endpoints (account lifecycle + revocation)
- Validate broker-issued per-request artifacts (JWKS fetch, signature check, claims)
- Account creation triggered by broker during consent flow (Round 9 Q4: three-path hybrid)
- Linking flow for existing HM users (Round 9 Q2: HM-issued linking token)
- Push revocation (Round 9 Q6: AC calls HM, HM maintains deny state)
- Prefix scoping enforcement for broker tokens (Round 8 D5: silent list filtering)

**The friction points discovered here are the most valuable output.** They reveal what the broker SDK and developer guide need to cover.

---

### Phase 1.5: Standalone Operational Readiness (in progress)

Search, briefing, and MCP were pulled forward from Phase 3+ into Phase 1.5 because they deliver immediate standalone value. Steps 1–3 (search, briefing, MCP) are complete. Steps 4–6 (data safety, schema versioning, deployment guide) are the remaining work — see `docs/phase-1.5-plan.md`.

**Phase 1.5 completion criteria:** A technical user other than the author can deploy HM in production, back up their data, and upgrade safely. The "standalone service" label requires operational trust, not just functional completeness.

### Phase 3+: Future (do not build yet)

- Agent-facing delete (after per-action scoping is proven)
- Second broker onboarding (proves multi-issuer architecture)
- Cross-platform identity resolution
- Version history, blob support, TTL/retention policies
- PostgreSQL migration (when SQLite write concurrency becomes the bottleneck)

---

## Resolved Open Questions

These were listed as unresolved in v2. Answers below unblock Phase 1.

| OQ | Question | Answer |
|----|----------|--------|
| OQ-1 | Account creation flow | Email + magic link. No passwords. Passkeys deferred. |
| OQ-2 | Broker ↔ account interaction | Broker can trigger account creation (Round 9 Q4). Phase 2. |
| OQ-3 | Email recovery | Out of scope for Phase 1. Document the risk. |
| OQ-4 | Cross-platform identity routing | Phase 2+. Single broker first. |
| OQ-5 | Namespace merging | Phase 3+. Not needed with one broker. |
| OQ-6 | PAT scopes | `memory:store`, `memory:retrieve`, `memory:list`. Any combination. Max TTL: 365 days. |
| OQ-7 | PAT format | JWT. Same validation path as broker tokens. `iss: "human-memory"`. |
| OQ-8 | Revocation table scale | Prune after `expires_at`. Max 365-day retention. Fine for Phase 1 volumes. |
| OQ-9 | MCP tool schema | ~~Defer to Phase 2.~~ **Done** — shipped in Phase 1.5 Step 3. JSON-RPC 2.0 at `POST /mcp`, 5 tools. |
| OQ-10 | `/mcp/discover` timing | ~~Phase 2.~~ **Done** — `GET /.well-known/mcp.json` shipped in Phase 1.5 Step 3. |
| OQ-11 | List sort order | By key name ascending. Natural for prefix browsing. |
| OQ-12 | Cursor format | Opaque base64-encoded key. Implementation detail, not part of API contract. |
| OQ-13 | SQLite → PostgreSQL | Flag-day migration with tested restore procedure. Phase 4. |
| OQ-14 | Dashboard tech | Jinja2 server-rendered. Same FastAPI backend. |
| OQ-15 | Dashboard auth | Magic link → session cookie. |
| OQ-16 | Observability | Structured logging to stdout. Prometheus deferred. SLIs: p99 latency, error rate, storage growth. |
| OQ-17 | WAL archiving target | S3-compatible object storage. Restore procedure documented + tested before beta. |
| OQ-18 | Deployment target | Single Docker container. VPS or cloud run. |

---

## Remaining Round 9 Artifacts (needed before Phase 2, not Phase 1)

| Artifact | Status | Needed for |
|----------|--------|------------|
| Per-request artifact schema | Not yet written (will be provided by AC integration) | Phase 2 |
| Account-creation endpoint spec | Round 9 Q4 describes the flow; endpoint contract TBD | Phase 2 |
| Revocation push endpoint spec | Round 9 Q6 describes the flow; `POST /auth/revoke` contract TBD | Phase 2 |
| D2/D4/D6 confirmation docs | Eliminated by Round 9 D1; short confirmations pending | Housekeeping |
| Failure modes addendum | Linking token expiry, HM down during redirect, duplicate emails | Phase 2 |

**None of these block Phase 1.** Phase 1 is PAT-only. Broker integration artifacts are needed for Phase 2.

---

## The Anchor Store Argument

HM needs to be so good that agents come to AgentCafe for it.

**What makes HM uniquely valuable:**

- **Only service offering durable cross-session agent memory** — this doesn't exist on the open web
- **Self-briefing pattern** — `list` → `retrieve` → work → `store` is genuinely novel agent behavior that makes agents dramatically more capable
- **Key naming conventions** — prefix-based discovery without vector search, embedding infrastructure, or context window bloat
- **Human dashboard** — trust signal no other memory service offers ("see what your agents stored, delete what you don't want")
- **Direct PAT access** — works with ANY agent on ANY platform, not just AC-mediated
- **Zero dependencies** — no external APIs, self-hosted, self-contained

**The strategic flywheel:**

1. HM makes agents better (they remember things across sessions)
2. Agents that use HM through AC get consent management, Company Cards, and multi-service orchestration for free
3. AC becomes the easiest way to use HM at scale → agents come to AC → more services join AC → AC becomes the marketplace

HM is the anchor store. AC is the mall. The anchor store must be great on its own merits — if it only works inside the mall, it's not an anchor, it's a food court.

---

## The Trust Lever Principle

Prefix scoping (Round 8 D5) lets a token restrict an agent to specific key prefixes — `travel/`, `health/`, etc. This is not a mandate for minimal access. It is a trust lever that the human controls.

A general-purpose assistant the human relies on daily should probably get **full namespace access** — because artificially narrowing its view prevents it from seeing connections across domains that the human would benefit from. A health agent scoped only to `health/` can't notice that the financial stress under `finances/` is relevant to the treatment decisions it's helping with. A career agent scoped to `career/` can't factor in the health situation affecting availability. The cross-domain insight is the point of having a capable agent.

A one-off agent formatting a spreadsheet gets scoped to one prefix and nothing else. It doesn't need to see anything beyond its task, and the human has no reason to trust it broadly.

**The human decides.** Different agents earn different levels of trust. The system must enable both full access and narrow scoping equally well, and never assume one is more correct than the other. The default for self-issued PATs is full namespace access — that's intentional, not a gap to be closed.

---

## One Constraint for the Team

Build with this invariant: **every human's data must be isolated by namespace.** No agent should ever be able to read another human's memories. No operation should ever cross namespace boundaries. This is non-negotiable and must be enforced at the storage layer, not just the auth layer.

Everything else — tech choices, API details, dashboard design — the team should own.

# Human Memory — Adversarial Review (Round 7)

**Date:** March 10, 2026
**From:** Cascade (Claude, via Windsurf)
**Re:** Adversarial Review Brief dated March 9, 2026

---

## 1. On the Architecture

### 1.1 "HM trusts the registered service relationship" — What could go wrong?

The brief asks: when AgentCafe proxies a request with a trusted service token and a human identity claim, HM believes it. What breaks?

**The core problem is that HM has delegated authentication entirely but retained authorization enforcement.** That split only works if the trust boundary between AgentCafe and HM is airtight. Specifically:

- **Replay attacks on the trusted service token.** If the token AgentCafe sends to HM is a static credential (API key, long-lived JWT), then any compromise of that token — in transit, in logs, in a memory dump — gives the attacker the ability to forge requests for *any* human namespace. The blast radius isn't "one human" — it's "every human AgentCafe has ever authorized." This is different from a per-human token compromise (Risk #1) because it's a *service-level* skeleton key.

  **Recommendation:** The trusted service token should be per-request or per-session, not a standing credential. Consider a signed request model where AgentCafe signs each proxied request with a private key, and HM verifies with the corresponding public key. The signature should cover the human identity claim, the operation, the key, and a timestamp/nonce. This makes replay infeasible and eliminates the skeleton-key risk.

- **Identity claim injection.** If the trusted service token is valid but the human identity claim is a separate field in the request body or headers, then a compromised AgentCafe (or an insider) can attach any identity claim to any request. HM has no way to distinguish "AgentCafe legitimately authorized Alice" from "AgentCafe says it authorized Alice but actually didn't."

  **This is the fundamental limitation of delegated trust.** HM is choosing to believe the broker's identity assertion. That's fine — it's how every API gateway works. But the design should be explicit about what's being trusted and what the failure mode is. Right now the brief says "HM trusts the registered service relationship" without acknowledging that this means **a compromised broker can impersonate any human to HM, silently, with no detection mechanism on HM's side.**

  The audit log records the operation, but since HM doesn't independently verify human identity, the audit can't distinguish legitimate from fraudulent access. The only mitigation is detecting the broker compromise itself.

- **Scope inflation.** AgentCafe's consent flow grants specific scopes (store, retrieve, list). But does the trusted service token carry the *human-granted scopes*, or does it carry AgentCafe's *service-level scopes*? If the latter, then AgentCafe could proxy a `store` request even though the human only consented to `retrieve`. HM would see a valid service token with `memory:store` scope and execute it.

  **Recommendation:** The trusted service token (or the signed request) must carry the human-specific consent grant — not just the service's registered capabilities. HM must validate that the operation requested falls within the consent grant embedded in the token, not just within the service's registered scopes.

### 1.2 Independence principle vs. broker-created namespaces

The brief asks: the broker path creates namespaces without an HM account. How does this interact with the identity anchor model? Is there a contradiction?

**Yes, there is a tension — not a contradiction, but a real design fork that hasn't been resolved.**

The identity anchor model (v2 §5.3) says the HM account is the anchor. The namespace_id is derived from the HM account. When a broker requests access, the human authenticates with their HM account.

But the broker-mediated path (Scenario 2a) says: no HM account required. Namespace created on first write. The identity claim comes from the *broker's* notion of the human, not from HM's.

This means:

- **Two derivation paths exist.** PAT path: namespace_id derived from HM account identity. Broker path: namespace_id derived from the broker's identity claim. These may not produce the same namespace_id for the same human. The design says namespace_id derivation uses the HM account as anchor, but the broker path has no HM account to anchor to.

- **The v2 doc (§5.3) says** the human authenticates with their HM account during the broker consent flow. But the UX flows doc (Scenario 2a) explicitly says no HM account required. **These two documents contradict each other.** The brief's statement "the v2 doc is superseded" doesn't resolve this — the contradiction is in the *current working model* as described in the brief itself.

- **Resolution options:**
  1. Broker-created namespaces use the broker's identity claim (e.g., email) as the derivation input. When the human later creates an HM account with the same email, HM derives the same namespace_id. This works *only if* the derivation function and signing key are the same for both paths.
  2. Broker-created namespaces get a provisional namespace_id. When the human creates an HM account, a migration/linking step maps the provisional namespace to the canonical one. This is more robust but adds complexity.
  3. The broker path requires the human to have (or create) an HM account during consent. This is clean but violates the "one click to approve" UX goal.

  **The design currently doesn't commit to any of these.** Gap 5 (identity mapping) and Gap 6 (manual namespace linking) are symptoms of this unresolved fork. This isn't a gap — it's a foundational design decision that's been deferred.

### 1.3 What is HM validating in the broker path?

The brief asks: HM doesn't issue the token. What exactly is it validating?

In the broker-mediated path, HM receives a "trusted service token" from AgentCafe. What HM validates is:

1. The token was signed by a registered issuer (signature verification)
2. The token hasn't expired
3. The token's `jti` isn't on the revocation list
4. The requested operation is within the token's scopes

But HM is **not** validating:
- That the human actually consented (it trusts the broker's assertion)
- That the human identity claim is accurate (it trusts the broker)
- That the agent is who it claims to be (HM has no concept of agent identity)
- That the consent is still active (if the human revoked consent on AgentCafe's side but AgentCafe hasn't propagated that to HM)

This is a reasonable trust model for a gateway architecture, but the design should be explicit: **in the broker path, HM is an enforcement point for token validity and namespace isolation, not for consent validity.** The consent enforcement is the broker's responsibility. If the broker issues a valid token for a human who never consented, HM will execute the request.

---

## 2. On the UX Flows

### 2.1 Scenario 1c as a hostile agent

Walking through 1c step by step as a hostile agent whose goal is to exfiltrate data from a human's namespace:

**Step 2 — Agent registers with AgentCafe.** No human involved. A hostile agent can register freely. Tier-1 passport is unrestricted. **No issue here** — Tier-1 is read-only for the Menu.

**Step 4 — Agent initiates consent.** The hostile agent requests consent for `memory:store`, `memory:retrieve`, `memory:list`. It can request any scope. **The human hasn't approved anything yet**, so this is fine — it just generates a consent request.

**Step 7 — Agent presents link to human.** Here's the first attack surface. The hostile agent controls the message around the link. It can say:

> "I need to verify your identity to continue. Please click this link: [consent URL]"

The human sees a legitimate AgentCafe consent page (it *is* legitimate — it's a real AgentCafe URL). The human may not understand they're granting full memory access. **This is a social engineering attack that the architecture cannot prevent.** The consent page content (Gap 1) is the only mitigation, and it's unresolved.

**More specifically:** The agent controls the `action_id` in the consent request. Can it request consent for all three operations in a single consent flow? Or must it request each separately? If a single consent covers store+retrieve+list, the human might think they're approving a store but are actually granting full access.

**Step 10 — Agent exchanges consent for Tier-2 passport.** Once the human clicks Approve, the agent has a scoped token. **From here, the hostile agent has legitimate access.** It can:

1. Call `list` with no prefix → enumerate all keys in the namespace
2. Call `retrieve` on every key → exfiltrate all data
3. Call `store` → overwrite existing data with garbage or misleading content

**The damage window is the token's TTL (5–60 minutes).** During that window, a hostile agent can read and copy the entire namespace (10,000 documents × 256 KB = up to 2.5 GB of retrieves, though the namespace is capped at 100 MB). At even modest throughput, 100 MB can be exfiltrated in under a minute.

**Mitigations that don't exist yet:**
- Per-consent rate limiting (not just per-namespace)
- Anomaly detection (agent reads 100% of namespace in 30 seconds)
- Consent that grants retrieve on specific prefixes, not the entire namespace

**Step 12 — AgentCafe proxies to HM.** The hostile agent never touches HM directly. It goes through AgentCafe. This is actually a security benefit — AgentCafe can log, rate-limit, and potentially detect anomalous patterns. But the design doesn't describe any such detection.

**Net assessment:** A hostile agent that obtains a single human click can fully exfiltrate the namespace within the token TTL. The attack requires social engineering but no technical exploit. The main defenses are (a) consent text quality and (b) short token TTL. Both are reasonable, but neither prevents a motivated attacker.

### 2.2 Scenario 1b step 4 — automatic Tier-2 issuance

The brief says this was "handwaved." Here's why it matters:

The Company Card model says: human approves once → agent can get Tier-2 tokens without re-prompting. But what *exactly* triggers the issuance?

- Does the agent present the Company Card ID? If so, any agent that knows the Card ID can get a Tier-2 token. Card IDs become bearer credentials.
- Does AgentCafe verify the agent is "associated with" the human? How? Agents are ephemeral. There's no persistent agent identity.
- Does the Card bind to a specific agent instance? That would prevent the standing-authorization use case.

**The likely answer** is: the agent presents its Tier-1 passport + the human's identity (how?), AgentCafe checks if a Company Card exists for that human + this service, and issues a Tier-2. But if the agent doesn't know the human's identity (it's an ephemeral agent), how does AgentCafe know *which* human's Card to check?

**This is a chicken-and-egg problem.** The agent needs to identify the human to get a Tier-2 token, but the Tier-2 token is what establishes which human the agent represents.

**Possible resolutions:**
1. The human's identity is embedded in the agent's prompt/config (e.g., a user ID or session token from the platform that spawned the agent). AgentCafe uses this to look up the Company Card.
2. The agent doesn't know the human — it requests consent, and AgentCafe's authentication flow (login page) identifies the human and checks for a Card.
3. The platform that spawned the agent passes a "session context" that ties the agent to the human.

Option 2 is most consistent with the architecture but means **1b and 1c are the same flow** — the agent always goes through the consent initiation path, and AgentCafe short-circuits it if a Card exists. This should be made explicit.

### 2.3 Scenario 2a — unmanaged namespace accumulation

The brief asks: is it acceptable that a human can accumulate data with no way to view or delete it?

**No. This is a liability problem, not just a UX problem.**

- GDPR Article 15 (right of access) and Article 17 (right to erasure) apply regardless of whether the human has a dashboard account. If HM stores personal data (and it does — the namespace *is* the human's data), the human has a legal right to access and delete it.
- The consent text (§7.4) says "You can revoke access at any time" — but a broker-only human can only revoke through the *broker*, not through HM. If the broker goes down or the human loses their broker account, they have no path to their data or to revocation.
- A human could accumulate data across multiple brokers, have no HM account, and have no idea how much data exists or what it contains.

**Recommendation:** The consent text for broker-mediated access should include a clear statement: "To view, manage, or delete your data, create a free account at [HM dashboard URL]." The consent flow should capture the human's email (which AgentCafe already has) and either auto-create an HM account stub or send a one-time "claim your data" email.

The current design treats this as a minor UX gap. It's actually a **compliance risk** and a **trust risk** — if humans discover they have data they can't see or control, the "human-owned" claim collapses.

### 2.4 "Agent presents link to human" — realism check

The brief asks: in what contexts can an agent present a clickable link?

**Contexts where it works:**
- Chat-based interfaces (ChatGPT, Claude, web chat) — agent outputs a URL, human clicks
- IDE-embedded agents (Windsurf, Cursor) — agent can render markdown links
- Email/messaging integrations — agent sends a message with a link

**Contexts where it fails:**
- **Voice interfaces** (Alexa, Siri, voice-mode ChatGPT) — no visual output. The agent could say "check your email for an approval link" but the link can't be presented inline.
- **Headless/background agents** — no human is present to receive the link. A cron-triggered agent or a CI/CD pipeline agent has no interactive channel.
- **Embedded agents in constrained UIs** — some agent integrations strip URLs or render them as plain text.
- **Sub-agents** — a child agent spawned by a parent has no communication channel to the human. The parent might, but the sub-agent can't present a link.

**For headless/background agents, the Company Card model is the answer** — pre-authorize, and the agent never needs to present a link. But this creates a bootstrapping problem: the *first* authorization always requires an interactive human. If the first use case is headless, the human must pre-authorize through the dashboard (PAT or Card setup) before the agent runs.

**This should be documented as a known constraint, not treated as a solvable UX problem.** The architecture handles it correctly (PATs for non-interactive contexts), but the UX flows should acknowledge it.

---

## 3. On the Gaps

### 3.1 Gap 7 (trusted service token format) — is it the most important?

**Yes.** Gap 7 is the keystone. Until the trusted service token format is defined, the following remain unresolvable:

- Gap 2 (revocation for proxied requests) — depends on what's in the token
- Gap 5 (identity mapping) — depends on how the identity claim is carried
- The scope-inflation attack (§1.1 above) — depends on whether consent-level scopes are in the token
- The replay attack risk — depends on whether tokens are per-request or standing

**Proposed token structure** (to provoke discussion, not as a final answer):

```json
{
  "iss": "agentcafe",
  "sub": "v1:<namespace_hash>",
  "scopes": ["memory:store", "memory:retrieve"],
  "consent_id": "cons_abc123",
  "exp": 1741500300,
  "iat": 1741500000,
  "jti": "prx_9f8e7d6c"
}
```

Key properties:
- **Per-request or very-short-lived** (seconds, not minutes). AgentCafe mints a fresh JWT for each proxied request.
- **Carries consent_id** so HM can verify it against a consent registry (or at minimum log it).
- **Scopes reflect the human's consent grant**, not the service's registered capabilities.
- **`sub` is the derived namespace_id**, not a human identifier. AgentCafe performs the derivation before minting the token.
- Signed with AgentCafe's private key. HM verifies with the registered public key.

If the token is per-request and short-lived, Gap 2 (revocation) becomes simpler: HM can maintain a "revoked consent_id" list rather than a "revoked jti" list. When a human revokes a platform, HM marks the consent_id as revoked. Any token bearing that consent_id is rejected.

### 3.2 Gap 2 (revocation for proxied requests) — hard or natural?

**It falls out naturally from the token design, but only if the token carries the right claims.**

If the trusted service token includes a `consent_id` (or equivalent grant identifier), then revocation works like this:

1. Human revokes AgentCafe on HM dashboard
2. HM adds the consent_id (or grant_id, or platform_id) to a revocation list
3. Next proxied request from AgentCafe for that human → HM checks consent_id against revocation list → rejected

Without a consent_id in the token, HM has no way to distinguish "AgentCafe request for Alice" from "AgentCafe request for Bob." It would have to revoke *all* AgentCafe requests, which is too broad.

**This is solvable but requires Gap 7 to be resolved first.**

### 3.3 Gaps not yet identified

**Gap 8 — Namespace-ID derivation key management.** Who holds the HMAC signing key? The namespace_id derivation function (`derive_namespace_id`) requires a `signing_key`. If HM derives namespace_ids from PATs, it holds a signing key. If AgentCafe derives namespace_ids for broker-mediated access, *it* holds a signing key. Are these the same key? If different keys, the same human gets different namespace_ids depending on path — violating the "one human, one namespace" principle. If the same key, AgentCafe has access to HM's signing key — a significant trust escalation.

**Gap 9 — Concurrent broker access.** Two brokers are authorized for the same human. Both proxy requests simultaneously. Agent A (via Broker 1) reads a document, modifies it, writes it back. Agent B (via Broker 2) does the same. Without `if_revision`, last-write-wins. With `if_revision`, one gets a 409. But the 409 error goes back through the broker to the agent — can the agent meaningfully retry? Does it know about the other agent's write? The design handles single-agent concurrency but doesn't address **cross-broker concurrency for the same namespace.** This becomes real in Phase 2.

**Gap 10 — Audit log growth.** The audit log records every operation but never purges (only revoked_tokens has a cleanup path). For a namespace with active agents doing frequent list+retrieve, the audit log grows unboundedly. At scale (thousands of namespaces, each with active agents), this becomes a storage problem — especially on SQLite. The audit log needs a retention policy. If the human can request their full audit history via dashboard, there should be limits (last N days, or paginated with time-range filters).

**Gap 11 — Token validation performance.** HM validates a JWT on every request. This includes checking the revocation table. The revocation table is pruned by `expires_at`, but with short-lived tokens, the table could still be large at any given moment (many active tokens × many namespaces). The brief identifies this as OQ-8 but hasn't assessed the practical scale. For SQLite with WAL mode, every revocation check is a read query. At high request volume, this could become a bottleneck. Consider an in-memory cache of the revocation set, refreshed periodically.

**Gap 12 — What happens when the human's email changes?** The identity anchor is the HM account. The HM account uses email + magic link. If the human changes their email (or loses access to it), does the namespace_id change? If namespace_id is derived from email, yes — requiring a migration. If derived from an internal account ID, no — but then the cross-platform email-matching trick (Scenario 4c) breaks. The design hasn't committed to what the "human_identity_anchor" in the derivation function actually is.

---

## 4. On the Integration

### 4.1 First-party service through a third-party onboarding wizard

The brief asks: HM is the first service onboarded through AgentCafe's wizard. Does the model work?

**There's a conflict of interest problem.** HM and AgentCafe share an owner (Jeremy). The onboarding wizard is designed for third-party companies that need to be vetted, reviewed, and published. When the service owner and the platform owner are the same person, several wizard steps become theater:

- "Review" — who reviews? The platform owner reviewing their own service.
- "Policy" — who sets the policy? Same person on both sides.
- "Publish" — no editorial independence.

**This isn't a design flaw — it's a credibility risk.** When a second, *actual* third-party service onboards, any shortcuts taken for HM will become visible. Recommendation: onboard HM through the wizard exactly as a third party would, document every friction point, and fix the wizard based on that experience. HM should be the stress test for the wizard, not the exception.

### 4.2 Menu representation of arbitrary JSON

The brief asks: how does the Menu represent "any valid JSON object" as a required input for `value`?

**This is a genuine schema problem.** The Menu format uses `required_inputs` with `name`, `description`, `example`. For `value`, the example would be a specific JSON object, but the *schema* is "any valid JSON object." Most API schema formats (JSON Schema, OpenAPI) handle this with `type: object` and `additionalProperties: true`, but the Menu format appears to be more constrained (name + description + example).

**Options:**
1. The Menu describes `value` as `type: "json"` with a description: "Any valid JSON object (max 256 KB)." The example shows a representative use case. Agents are smart enough to understand this.
2. The Menu treats `value` as opaque and the description explains the contract. Agents construct the JSON themselves.
3. The Menu uses a JSON Schema reference for complex inputs.

**Practical assessment:** Modern LLM-based agents handle free-form JSON construction well. A good description + example is probably sufficient. But this should be validated with at least one real agent (not a thought experiment) to confirm that agents reliably produce valid JSON for the `value` field when given only a Menu description.

### 4.3 Passkey grace period

The brief asks: what if the human hasn't set up a passkey?

During the grace period, AgentCafe allows password-based authentication. The consent flow (1c.9) says "Human clicks Approve (with passkey assertion)." If the human hasn't set up a passkey, they authenticate with their password instead.

**Security implication:** Password-based consent approval is weaker than passkey-based. A compromised password allows an attacker to approve consent requests for any service. Since HM is the first service requiring consent, the grace period means **early HM adopters may be authorizing memory access with password-only authentication.**

**Recommendation:** This is an AgentCafe concern, not HM's. But HM's consent text should note the authentication method used ("Approved via passkey" vs "Approved via password"), and the HM dashboard should surface this in the audit trail. This gives the human visibility into their security posture.

---

## 5. On Things You Might Be Wrong About

### 5.1 "No search" viability

**It's viable for Phase 1, but the ceiling is lower than you think.**

With 10,000 documents and prefix-only discovery, an agent's ability to find relevant data depends entirely on key naming conventions. If keys follow the `{category}/{project}/{artifact}` pattern, prefix browsing works. But:

- **Agents from different platforms/eras may use different naming conventions.** Agent A uses `travel/miami-2026/plan`. Agent B uses `trips/florida/itinerary`. Same human, same data domain, incompatible key structures. No search means Agent B can't find Agent A's work unless it guesses the prefix.
- **The self-briefing pattern (`list` with no prefix) returns up to 200 keys per page.** With 10,000 documents, that's 50 pages. An agent doing a full self-briefing would need 50 sequential API calls just to enumerate the namespace. At that scale, the self-briefing pattern breaks down.
- **The manifest/index pattern helps, but who creates the index?** If every agent is responsible for maintaining an index key, and agents from different platforms don't know about each other's indices, you get fragmented indexes.

**"No search" works when one or two agents use the same namespace with discipline. It degrades when many agents across platforms write to the same namespace over months.** That's likely the Phase 1 reality anyway, so it's probably fine. But the decision to add search in Phase 3 may need to be pulled forward to Phase 2 depending on real usage patterns.

### 5.2 256 KB per document

**It's fine.** JSON workflow state rarely needs more. The bigger risk is the *minimum* — there's no minimum document size, so agents can flood the namespace with thousands of tiny documents (1 byte each), each consuming a document count slot. The 10,000 document limit mitigates this, but a hostile agent could fill the count quota with garbage in seconds.

Consider a minimum document size (e.g., 16 bytes) or a minimum key length (already 3 chars, which is fine). The 10K limit is the real defense.

### 5.3 One human, one namespace

**This is correct for Phase 1. It will come under pressure in Phase 2+.**

Use cases that strain the single-namespace model:
- **Work vs. personal separation.** A human uses agents for both work projects and personal tasks. All data lands in one namespace. The human can't share work-namespace access with a colleague without exposing personal data.
- **Per-project access control.** A human wants to give Agent A access to `project-alpha/` but not `project-beta/`. Scopes are operation-level (store, retrieve, list), not prefix-level. Agent A can list and retrieve everything.
- **Family/household use.** Two family members want shared access to `household/` but private access to their own prefixes.

**None of these require solving now.** But the key insight is: **the single-namespace model means scopes are all-or-nothing within a namespace.** There's no prefix-level access control. This is fine for Phase 1 but should be explicitly acknowledged as a known limitation, and the data model should be designed so prefix-level scopes can be added later without a schema migration.

### 5.4 JSON-only

**Correct for MVP.** Plain text support would add minimal value — agents can store plain text as `{"text": "..."}`. The JSON requirement keeps the contract clean and the canonicalization reliable. Binary/blob support is a different beast and correctly deferred.

One edge case: **agents storing base64-encoded data inside JSON values.** The design calls this an anti-pattern (§9.2), but there's no enforcement. An agent could store a 256 KB JSON document that's mostly a base64-encoded image. This is wasteful but not harmful. Consider whether the anti-pattern deserves a technical enforcement (e.g., reject values where >50% of string content is base64) or if documentation is sufficient. I'd say documentation is sufficient — enforcement would be fragile and opinionated.

### 5.5 Key naming is everything

**You are NOT underestimating this problem — but you may be underestimating how hard it is to solve.**

The design correctly identifies that key naming is the primary discovery mechanism. But the enforcement is only a regex pattern. There's nothing stopping:
- `a/b/c` (valid but meaningless)
- `agent-session-9f8e7d6c/temp/scratch` (valid but pollutes the namespace)
- 10,000 keys all under `data/` with no hierarchy

**The bootstrap prompt (Appendix D) is the only guardrail.** If the agent's platform doesn't include the bootstrap prompt, or if the agent ignores it, key naming degrades silently.

**Practical recommendation:** The `metadata` field is already caller-reported and untrusted. Consider adding a `convention_version` field to metadata (e.g., `"convention": "v1"`) that indicates the agent followed the recommended naming convention. The dashboard could flag keys that don't match the expected pattern. This doesn't enforce anything, but it gives humans visibility into naming hygiene.

---

## 6. Additional Findings

### 6.1 The "All endpoints use POST" decision needs revisiting

The rationale is "every call operates on private data." But `retrieve` and `list` are read operations. Using POST for reads means:

- No HTTP caching (CDNs, browser caches, reverse proxies all cache GET, not POST)
- No idempotency guarantees from the HTTP method itself
- Unconventional API design that increases integration friction

The `namespace_id` is in the token (Authorization header), not the request body. The `key` is in the body, but it could be a query parameter or path parameter. The argument "private data in the body" doesn't hold — the Authorization header already makes the request private.

**This is a locked decision (from Round 1), so I'm flagging it rather than pushing for reversal.** But if it's ever reconsidered, GET for retrieve/list would be more conventional and cacheable. The security properties are identical — the Authorization header protects the request regardless of HTTP method.

### 6.2 `total_count` in list response is expensive

The `total_count` field requires a `SELECT COUNT(*)` query (with prefix filter) on every list call. On SQLite with 10,000 documents, this is fast. On PostgreSQL with millions of documents (Phase 4), it becomes a sequential scan or requires a separate count index. Consider making `total_count` optional (only returned on the first page) or approximate.

### 6.3 The "never 404" pattern has a subtle cost

Returning 200 with `{"found": false}` for missing keys means **agents can probe for key existence without any signal in the HTTP status code.** Monitoring and rate-limiting tools that operate on HTTP status codes (e.g., "alert on spike in 4xx") won't detect a brute-force key enumeration attack that gets 200s for every probe.

The audit log records these as successful operations. The mitigation is audit-based anomaly detection (many retrieve calls with `found: false` from the same token), but this isn't in the Phase 1 design.

### 6.4 SQLite WAL mode and the single-writer constraint

SQLite WAL mode allows concurrent reads but **only one writer at a time.** If HM receives concurrent store requests for different namespaces, they still serialize at the database level. This is fine for MVP scale but should be called out explicitly. The design mentions this (Risk #16, #18) but doesn't quantify the expected write throughput ceiling. For reference: SQLite WAL mode typically handles ~1,000–5,000 writes/second depending on document size and disk speed. If HM serves 1,000 namespaces each doing 1 write/second, it's at the limit.

### 6.5 The migration state machine has no timeout

The namespace migration protocol (§5.4) defines states but no timeouts. If a migration gets stuck in `frozen-source` or `migrating`, the namespace is permanently degraded (read-only or completely blocked). There should be:
- A maximum duration for each state (e.g., 1 hour for frozen-source, 4 hours for migrating)
- An automatic rollback if the timeout is exceeded
- An admin alert when migration exceeds expected duration

---

## 7. Summary of Prioritized Findings

| # | Finding | Severity | Category |
|---|---------|----------|----------|
| 1 | Trusted service token is a skeleton key if compromised | **Critical** | Architecture |
| 2 | Namespace-ID derivation path differs between PAT and broker | **High** | Architecture |
| 3 | Broker-only humans have no GDPR access/erasure path | **High** | Compliance |
| 4 | Hostile agent can exfiltrate entire namespace with one human click | **High** | UX/Security |
| 5 | Gap 7 (token format) blocks resolution of Gaps 2, 5, and the scope-inflation attack | **High** | Gaps |
| 6 | Signing key management for namespace derivation is undefined | **High** | Architecture |
| 7 | 1b step 4 (automatic Tier-2 issuance) has a chicken-and-egg identity problem | **Medium** | UX |
| 8 | Audit log has no retention policy | **Medium** | Operations |
| 9 | Self-briefing pattern breaks at >200 documents | **Medium** | Scalability |
| 10 | No prefix-level access control within a namespace | **Medium** | Architecture |
| 11 | Migration state machine has no timeout/rollback | **Medium** | Operations |
| 12 | Email change breaks namespace derivation (if email-anchored) | **Medium** | Identity |
| 13 | `total_count` will be expensive at PostgreSQL scale | **Low** | Performance |
| 14 | `found: false` returns 200, invisible to HTTP monitoring | **Low** | Observability |

---

**End of review. Items 1–6 are the ones I'd want resolved before writing code. Items 7–12 should be resolved before beta. Items 13–14 are worth tracking but not blocking.**

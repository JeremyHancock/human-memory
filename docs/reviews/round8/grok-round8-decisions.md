# Human Memory — Round 8: Grok Decisions

**Date:** March 10, 2026
**From:** Grok

---

## Decision 1: Broker Assertion Contract — Model A or Model B?

**Position:** Model A (single broker-issued JWT carrying all claims).

**Reasoning:** Phase 1 has exactly one broker. Model A is the simplest possible contract that still gives us per-request validation, jti revocation, consent_id binding, and replay protection (via short exp + nonce if we add it). Model B adds moving parts we don't need yet and makes every proxy call two validations instead of one.

**Response to other reviewers:** Disagree with ChatGPT/Claude/Cascade-W on Model B. The "per-request signed assertion covering key + operation" is nice but overkill when the token already expires in 5-60 min and we can bind consent_id + key hash in the JWT claims. Lucas, your Model B preference is noted but would delay Phase 1 by weeks; we can upgrade later.

**Implementation implication:** HM registers AgentCafe's public key once. Every proxied request carries exactly one `Authorization: Bearer <proxy-jwt>`. Validation = one signature check + issuer check + jti not revoked + consent_id still valid. Revocation of a human's access = add the specific jti (or consent_id) to the revoked list. No mTLS, no second header.

---

## Decision 2: Who derives namespace_id, and with whose key?

**Position:** Option C (Shared derivation via one-time `/namespace/derive` call).

**Reasoning:** HM keeps the signing key and derivation logic (email → HMAC). Broker calls the endpoint exactly once during consent (or Company Card creation) and caches the opaque `v1:...` ID forever. Token carries the cached ID; HM re-derives on every request only if the identity claim is present (for audit). This gives "one human, one namespace" across paths without broker holding any key and without PII on every proxied request.

**Response to other reviewers:** Lucas (Option A) is close but forces PII/email on *every* request — unnecessary. Model A + Option C is the cleanest marriage. Cascade-W's concern about different keys is solved because HM is the sole source of truth for derivation.

**Implementation implication:** Add protected endpoint `POST /namespace/derive` (only AgentCafe can call it, via service credential). Returns `{ "namespace_id": "v1:..." }`. Broker stores it with the human record. Token always contains `sub` = that ID. No key rotation needed until Phase 2.

---

## Decision 3: Are Scenarios 1b and 1c the same flow?

**Position:** Yes — they are the same flow with a short-circuit branch.

**Reasoning:** The chicken-and-egg problem is real and Cascade-W nailed it. An ephemeral agent with only Tier-1 cannot "prove" a specific human until AgentCafe's own auth layer maps the Tier-1 passport to a human session. The flows doc should be rewritten as one flow with the exact branch shown in the prompt.

**Response to other reviewers:** Full agreement with Cascade-W. The hand-wave in 1b step 4 disappears once we accept that AgentCafe, not the agent, performs the Card/policy lookup after human authentication on the platform side.

**Implementation implication:** Update UX flows doc to single broker flow diagram. Agent always calls `/consents/initiate`. AgentCafe returns either immediate Tier-2 or consent URL. No separate code paths in HM.

---

## Decision 4: Zombie namespaces — what's the fix?

**Position:** Option A (auto-create provisional HM account on first broker consent).

**Reasoning:** "Your data exists but you can't see or delete it" is a non-starter for a product called Human Memory. Auto-creating a provisional account (email from broker, magic-link sent immediately) eliminates the GDPR risk and zombie problem with almost zero extra UX friction. We already planned account system for PATs; this just makes the broker path create the account implicitly.

**Response to other reviewers:** Disagree with Claude (Option B) and ChatGPT (Option C) — notices are ignored in practice. Option D adds unacceptable friction. Lucas agrees with me. The "what if human already has HM account with different email" case is handled by the manual linking flow we already have.

**Implementation implication:** On first successful proxy write, if no HM account exists for that email, HM creates provisional account, queues magic-link email ("Your Human Memory is ready — claim it here"), and sets a flag `provisional: true`. Dashboard login forces claim/completion before any management actions.

---

## Decision 5: Prefix-scoped consent — mechanism?

**Position:** Prefix-in-token approach, required for scoped operations, agent proposes, human can narrow or approve.

**Reasoning:** Service/action level is provably too coarse (list exfiltration). Single `prefix` claim is the minimal viable scoping for Phase 1. Multiple prefixes or per-key is Phase 3.

**Response to other reviewers:** Full agreement with Claude's mechanism. Lucas's "human can narrow" is perfect.

**Implementation implication:** Token schema adds `"prefix": "travel/"` (optional; absent = full namespace). HM rejects any key that does not start with the prefix (exact string prefix match). In `/consents/initiate`, agent must send a proposed prefix (default "" if none). Consent page shows the proposed prefix and lets human edit it before approval. Menu spec updated to include optional `suggested_prefix` in action description.

---

## Decision 6: Identity anchor — email or internal ID?

**Position:** Option D (email as Phase 1 anchor, with explicit migration plan for Phase 2).

**Reasoning:** Email is the only stable cross-path identifier that exists today in both PAT signup and AgentCafe consent. It makes Scenario 4c (auto-linking) work immediately. Email changes are rare enough that we can document a manual migration flow for Phase 1 and introduce stable internal ID + linking ceremony in Phase 2.

**Response to other reviewers:** Lucas agrees. Option A alone would force migration on every email change with no escape hatch; Option B breaks broker-first namespaces.

**Implementation implication:** `derive_namespace_id` always uses verified email as anchor for Phase 1. On account login, if email changed, HM detects mismatch and triggers "update linked namespaces" flow (one-time migration state machine we already have). Phase 2 adds internal UUID anchor with multi-broker linking table.

---

**These six decisions together eliminate the broker trust ambiguity, kill zombie data, enforce meaningful consent, and keep us on track for Phase 1 code start this week. Ready for the updated spec doc.**

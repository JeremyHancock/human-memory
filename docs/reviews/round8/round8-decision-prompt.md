# Human Memory — Round 8: Decision-Forcing Review

**Date:** March 10, 2026
**From:** Jeremy (via Claude/Cascade synthesis)
**To:** Grok, ChatGPT, Cascade (Windsurf)
**Purpose:** Force decisions on the 7 Tier-1 gaps identified in Round 7. No more open-ended review — we need positions.

---

## Context

Round 7 produced four independent reviews (Grok, ChatGPT, Cascade/Windsurf, Claude/Cascade synthesis). All four converged on the same central weakness: **the broker-to-HM trust contract is undefined, and everything important depends on it.**

The gap inventory grew from 7 to 28 items. But most are Tier 2/3. This round focuses on the **7 Tier-1 gaps that must be resolved before code.**

Below are 6 specific decision points. For each one:

1. **State your position** (pick an option or propose an alternative)
2. **Respond to the other reviewers' positions** where you disagree
3. **Be specific** — if you pick an option, say what it implies for implementation

You have access to all four Round 7 reviews. Here are the key disagreements and open questions distilled from them.

---

## Decision 1: Broker Assertion Contract — Model A or Model B?

When AgentCafe proxies a request to HM, what does HM receive?

**Model A (Grok's position):** One JWT, broker-issued, carrying all claims.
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
Simple. One token to validate. Broker is effectively an auth issuer for HM.

**Model B (ChatGPT's position, endorsed by Claude and Cascade-W):** Two-layer verification. AgentCafe sends:
- A **service credential** proving "I am AgentCafe" (e.g., mTLS, signed header, or a service JWT)
- A **signed human assertion** carrying the human binding, consent-level scopes, consent reference, expiry, audience=HM, nonce

HM validates both independently. Separates "which broker is calling" from "which human and which rights."

**Cascade-W's addition:** The assertion should be **per-request** — the signature covers the human identity claim, operation, key, and timestamp/nonce. This makes replay infeasible.

**Key tradeoff:** Model A is simpler but conflates broker identity with human binding (revoking a broker's key revokes all humans). Model B is more complex but gives cleaner revocation, audit, and multi-broker extensibility.

**Your question:** Which model? If Model A, how do you handle per-human revocation without revoking the entire broker? If Model B, is the complexity justified for Phase 1 with a single broker?

---

## Decision 2: Who derives namespace_id, and with whose key?

The `derive_namespace_id()` function takes a `human_identity_anchor` and a `signing_key`. In Phase 1, there are two paths:

- **PAT path:** Human creates PAT from HM dashboard. HM derives namespace_id from the HM account. HM holds the signing key.
- **Broker path:** AgentCafe proxies a request. Namespace_id must appear in the token/assertion. But who derived it?

**Option A: HM always derives.** Broker sends a verified identity claim (e.g., email). HM derives namespace_id from it using HM's signing key. Broker never sees or computes namespace_id.
- *Pro:* HM controls the key. One derivation path. Broker can't forge namespace_ids.
- *Con:* HM receives PII (email) in the broker path, even if only at derivation time. Adds a derivation step to every proxied request.

**Option B: Broker derives.** AgentCafe derives namespace_id and puts it in the token. HM trusts it.
- *Pro:* HM never sees identity. Clean storage/account separation.
- *Con:* Broker must hold the signing key (or a shared key). Broker can forge namespace_ids. Different brokers with different keys = different namespace_ids for the same human.

**Option C: Shared derivation.** HM publishes a derivation endpoint (`POST /namespace/derive` with identity claim). Broker calls it during consent, caches the result. Broker includes the derived namespace_id in the assertion. HM can verify it.
- *Pro:* HM controls derivation. Broker doesn't hold the key. Verifiable.
- *Con:* Adds a network call during consent. HM still receives the identity claim.

**Cascade-W's observation:** If PAT path and broker path use different signing keys, the same human gets different namespace_ids. "One human, one namespace" breaks.

**Your question:** Which option? What is the `human_identity_anchor` — email, internal HM account ID, or something else?

---

## Decision 3: Are Scenarios 1b and 1c the same flow?

**Current state:** The UX flows doc describes two separate broker scenarios:
- **1b:** Human already authorized (Company Card or prior consent). Agent "obtains Tier-2 without human interaction." Step 4 is hand-waved.
- **1c:** Human has NOT authorized. Full consent flow (initiate → approve → exchange → order).

**Cascade-W's argument:** These are the same flow. The agent always calls `POST /consents/initiate`. AgentCafe checks for an existing Company Card or consent policy. If found → short-circuit (auto-issue Tier-2, no consent page). If not → full consent flow.

The chicken-and-egg problem: in 1b, how does the agent prove it's acting for *this* human in a Tier-1 request? It can't — because the agent is ephemeral and doesn't carry persistent human identity. The consent/Card lookup happens at the AgentCafe authentication step, not at the agent's request.

**Implication if yes:** The UX flows doc simplifies to one broker flow with a branch:

```
Agent registers → browses Menu → initiates consent →
  AgentCafe authenticates human →
    IF Card/policy exists: auto-issue Tier-2
    ELSE: present consent page → human approves → issue Tier-2
  → Agent orders → AgentCafe proxies → HM executes
```

**Your question:** Is this the correct model? If not, explain how 1b step 4 actually works — how does an ephemeral agent with only a Tier-1 passport trigger Company Card lookup for a specific human?

---

## Decision 4: Zombie namespaces — what's the fix?

A human uses HM via AgentCafe (Scenario 2a). A namespace is created. The human has no HM account. They cannot view, manage, or delete their data from HM's dashboard.

All four reviewers flagged this. Cascade-W elevated it to a GDPR compliance risk (Articles 15/17 apply regardless of dashboard account).

**Option A (Grok):** Auto-create a provisional HM account on first broker consent, using email from broker. Force dashboard linking before data accumulates.
- *Pro:* Eliminates zombie namespaces entirely.
- *Con:* HM depends on broker for truthful email. PII flows through broker path. New account creation vector bypasses HM's signup. What if human already has HM account with different email?

**Option B (Claude):** Don't auto-create. Instead: (1) consent page includes "claim your memory" CTA with HM dashboard URL, (2) post-first-write notice from AgentCafe that agent can relay, (3) HM landing page has a "claim your memory" flow.
- *Pro:* Keeps broker path clean. Preserves independence. Humans are informed but not forced.
- *Con:* Doesn't guarantee humans act. Zombie namespaces still possible if human ignores notices.

**Option C (ChatGPT):** Be honest about the state. Call it "managed-but-not-yet-self-served storage." Accept the tradeoff, document it clearly, don't hide it.
- *Pro:* Honest. No extra complexity.
- *Con:* Doesn't address GDPR. "Your data exists but you can't see or delete it" is a hard sell for "human-owned."

**Option D: Require HM account during broker consent.** The consent page redirects to HM for account creation (or login) before approval completes.
- *Pro:* No zombie namespaces. Clean identity anchor.
- *Con:* Violates the "one click to approve" UX goal. Adds friction to broker onboarding. May require HM and AgentCafe to coordinate a redirect flow.

**Your question:** Which option? Can you live with the tradeoffs? Is there a hybrid?

---

## Decision 5: Prefix-scoped consent — mechanism?

All four reviewers agreed that service/action-level consent is too coarse. `memory:list` is namespace reconnaissance. A human who approves "save my travel plan" shouldn't inadvertently grant full namespace browsing.

**Proposed mechanism (Claude):** Add a `prefix` claim to the token:

```json
{
  "scopes": ["memory:store", "memory:retrieve", "memory:list"],
  "prefix": "travel/"
}
```

HM enforces: if `prefix` exists, reject any operation on a key that doesn't start with that prefix. Flat namespace in storage, prefix-scoped authorization.

**Open questions:**
- Should prefix be required or optional? (If optional, agents can still request full-namespace access.)
- Can a token have multiple prefixes? (e.g., `"prefixes": ["travel/", "preferences/"]`)
- Who decides the prefix — the agent (in the consent request), the human (on the consent page), or the service (in the onboarding config)?
- Does AgentCafe's consent flow currently support passing a prefix constraint? If not, what needs to change?
- Is prefix granularity enough, or do we need per-key scoping?

**Your question:** Is the prefix-in-token approach correct? Answer the open questions above. If you disagree with the mechanism, propose an alternative.

---

## Decision 6: Identity anchor — email or internal ID?

The `human_identity_anchor` in `derive_namespace_id()` must be something stable, unique, and consistent across paths.

**Option A: Verified email.**
- Same email across PAT path and broker path → same namespace_id. Cross-platform matching (Scenario 4c) works automatically.
- But: email changes require namespace migration. And HM must trust that the broker's "verified email" is actually verified.

**Option B: Internal HM account ID** (UUID assigned at account creation).
- Stable regardless of email changes. Clean internal identifier.
- But: broker path creates namespaces before HM account exists (Scenario 2a). No internal ID to derive from. Cross-platform email matching (Scenario 4c) breaks — namespace_id is opaque and unrelated to email.

**Option C: Broker-provided stable identifier** (e.g., AgentCafe user ID).
- Works for broker path. Broker always has its own user ID.
- But: PAT path uses HM account, which has no AgentCafe user ID. Two brokers have different user IDs → different namespace_ids → "one human, one namespace" breaks.

**Option D: Email as Phase 1 anchor, with migration plan for Phase 2.**
- Use email now (it works for single-broker Phase 1 and enables Scenario 4c).
- Document that email changes require migration.
- Phase 2 introduces a stable internal ID + linking ceremony for cross-broker unification.

**Your question:** Which option? If D, what's the migration trigger — does HM detect email change at login, or does the human request it?

---

## Response Format

For each decision (1–6):

```
## Decision N: [title]

**Position:** [your choice or alternative]

**Reasoning:** [why, in 2-3 sentences]

**Response to other reviewers:** [where you agree/disagree with specific positions]

**Implementation implication:** [what this means concretely for the design or code]
```

If you think a decision is premature or needs more information, say so — but also state what your best guess would be if forced to decide today.

---

**End of prompt. Make your calls.**

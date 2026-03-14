# Human Memory — Round 8: Cascade (Windsurf) Decisions

**Date:** March 10, 2026
**From:** Cascade (Claude, via Windsurf)

---

## Decision 1: Broker Assertion Contract — Model A or Model B?

**Position:** Model B (two-layer verification), but scoped for Phase 1 pragmatism.

**Reasoning:** Model A conflates two independent trust questions — "is this a legitimate broker?" and "does this human consent to this operation?" — into a single token. That's fine until you need to revoke one human's access without rotating the broker's key, or until you add a second broker and need to audit which human's consent was exercised on which request. Model B separates these cleanly. The complexity cost is real but bounded — it's two signature verifications instead of one.

**Response to other reviewers:**

- **Grok (Model A):** The simplicity argument is strong for Phase 1 with one broker, but the design explicitly states it must support multiple brokers and direct access. Building Model A now and migrating to Model B later means changing the trust contract after production data exists — that's a harder migration than building Model B from the start. The per-human revocation problem in Model A is solvable (consent_id in the JWT, revocation list keyed on consent_id), but at that point you've added most of Model B's complexity to Model A's structure anyway.

- **ChatGPT/Claude (Model B):** Agree. My Round 7 addition (per-request signatures covering operation + key + timestamp) remains important but can be Phase 1.5 — start with a short-lived signed assertion (30-second TTL, minted per-order by AgentCafe) rather than a full per-request signature. This gets 90% of the replay protection at much lower implementation cost.

**Implementation implication:**

Phase 1 concrete design:

1. **Service credential:** AgentCafe authenticates to HM via mTLS or a long-lived service API key in a header (`X-Service-Key`). HM validates against a registered issuer table. This proves "I am AgentCafe."

2. **Human assertion:** A short-lived JWT (30-second TTL) signed by AgentCafe's private key, carried in the `Authorization: Bearer` header. Claims:
   ```json
   {
     "iss": "agentcafe",
     "sub": "<namespace_id>",
     "scopes": ["memory:store"],
     "consent_ref": "cons_abc123",
     "aud": "human-memory",
     "exp": 1741500030,
     "iat": 1741500000,
     "jti": "ast_7f3e2a1b"
   }
   ```
   - `consent_ref` enables per-human revocation without touching the broker key.
   - `aud: "human-memory"` prevents token reuse against other services.
   - 30-second TTL makes replay impractical without a nonce.
   - `jti` is unique per assertion for audit correlation.

3. HM validates: (a) service credential matches registered issuer, (b) assertion signature valid against issuer's public key, (c) `aud` matches, (d) not expired, (e) `consent_ref` not on revocation list, (f) `jti` not on revocation list, (g) scopes cover the requested operation.

This is Model B with two concrete artifacts. The service credential is the "which broker" layer; the assertion is the "which human, which rights" layer.

---

## Decision 2: Who derives namespace_id, and with whose key?

**Position:** Option A — HM always derives. With a critical caveat.

**Reasoning:** The "one human, one namespace" principle requires exactly one derivation authority. If the broker derives, you need shared keys or a coordination protocol. If HM derives, it controls the mapping unilaterally. The PII concern (HM sees email during derivation) is manageable — HM already has an account system that stores email. The derivation step receives the email, computes the HMAC, and discards the raw input. The email is *transient* in the broker path, *stored* in the account path. Both are defensible.

**Response to other reviewers:**

- **Option B (broker derives):** Fundamentally incompatible with "one human, one namespace" unless all brokers share a signing key. Sharing a signing key means any broker can forge namespace_ids for any human — that's worse than the skeleton-key problem I flagged in Round 7. Reject.

- **Option C (shared derivation endpoint):** This is Option A with extra steps. The endpoint receives the identity claim, derives namespace_id, and returns it. That's just HM deriving with a network boundary. I'd simplify: rather than a separate endpoint, the derivation happens inline during the proxied request. AgentCafe sends the identity claim in the assertion; HM derives namespace_id from it using HM's key. No separate call, no caching, no synchronization.

**The critical caveat:** If HM always derives, then the broker path and PAT path must use the **same identity anchor** as input to the derivation function. If PAT path uses `HM_account_id` and broker path uses `email`, you still get two namespace_ids. This ties directly to Decision 6.

**Implementation implication:**

- HM holds a single HMAC signing key (HSM-backed in production, env var in MVP).
- The human assertion from the broker includes a `human_identity` claim (the identity anchor — see Decision 6).
- On every broker-proxied request, HM extracts `human_identity` from the assertion, calls `derive_namespace_id(human_identity, signing_key)`, and uses the result as the namespace partition key.
- The `sub` field in the broker's assertion becomes **advisory, not authoritative**. HM re-derives and verifies it matches. If it doesn't match, the request is rejected. This prevents a compromised broker from routing requests to the wrong namespace.
- For PATs, HM derives namespace_id from the same identity anchor at PAT creation time and embeds it in the PAT's JWT claims. No re-derivation needed on each request — the PAT's `sub` is authoritative because HM issued it.

Wait — this creates a subtlety. If the broker's assertion carries a `sub` (namespace_id) and HM re-derives to verify, then HM *must* receive the raw identity anchor in the broker path to perform derivation. That means the assertion must carry both `sub` (the claimed namespace_id) and `human_identity` (the raw anchor for verification).

Alternatively: the assertion carries only `human_identity`. HM derives `sub` from it on every request. The broker never knows the namespace_id. This is cleaner but means the broker can't include `sub` in its own audit logs. I prefer this cleaner version — the broker logs the `human_identity` (which it already knows), and HM logs the derived `sub`. Cross-referencing uses the derivation function.

**Final position:** The broker assertion carries `human_identity` (the anchor). HM derives `sub` on every request. The `sub` field is absent from the broker's assertion — HM computes it.

---

## Decision 3: Are Scenarios 1b and 1c the same flow?

**Position:** Yes. They are one flow with a branch.

**Reasoning:** An ephemeral agent with a Tier-1 passport has no persistent human identity. It cannot trigger a Company Card lookup on its own because it doesn't know *who* it's working for until the human authenticates. The only way 1b works is if the human has already authenticated to the agent's platform (the platform that spawned the agent), and that platform passes the human's identity to AgentCafe. But that's not what the flow describes — it describes the agent independently discovering it needs Tier-2 and obtaining it.

The actual mechanism must be:

1. Agent calls `POST /consents/initiate` with service_id and its Tier-1 passport.
2. AgentCafe returns a consent URL (always).
3. Agent presents the URL to the human (always).
4. Human opens the URL → **AgentCafe authenticates the human** (login or session).
5. AgentCafe checks: does this (now-identified) human have a Company Card or active consent for this service?
   - **Yes:** Skip the consent page. Auto-approve. Return consent token.
   - **No:** Show consent page. Human approves. Return consent token.
6. Agent exchanges consent for Tier-2 passport.
7. Flow continues.

**The key insight:** The human authentication happens at step 4, not before. The agent doesn't need to know who the human is — the consent URL is the identity bridge. The difference between 1b and 1c is what happens *after the human clicks the link*, not before.

**Response to other reviewers:** I don't think anyone disagrees here. The prompt correctly identifies this as hand-waved. The unified flow resolves it.

**Nuance — Company Card auto-approve UX:** When the human clicks the link and is auto-approved (Card exists), what do they see? Options:
- A brief confirmation page: "Access approved via your Company Card [Card name]. You can manage this at [dashboard URL]." (2-second redirect)
- Nothing — the consent URL resolves, the agent gets the token, and the human sees no page at all.

I recommend the brief confirmation page. Silent auto-approve is jarring — the human clicked a link and nothing happened. A 2-second confirmation gives feedback and a dashboard CTA.

**Implementation implication:**

The UX flows doc simplifies to:

```
## Scenario 1b/c (unified): Via AgentCafe

1. Agent registers → Tier-1 passport.
2. Agent browses Menu → sees HM with human_authorization_required.
3. Agent calls POST /consents/initiate → gets consent_url.
4. Agent presents consent_url to human.
5. Human opens URL → authenticates with AgentCafe.
6. AgentCafe checks for Company Card / active consent:
   a. EXISTS → brief confirmation page → auto-issue Tier-2.
   b. NOT EXISTS → consent page → human approves → issue Tier-2.
7. Agent exchanges approved consent for Tier-2 passport.
8. Agent calls POST /cafe/order with Tier-2 passport.
9. AgentCafe validates, proxies to HM.
10. HM validates, derives namespace_id, executes.
```

One flow. One implementation. Branch at step 6.

---

## Decision 4: Zombie namespaces — what's the fix?

**Position:** Hybrid of B and D. Call it **"B+: informed opt-in with a soft gate."**

**Reasoning:** I want to avoid two extremes — (1) auto-creating HM accounts without human intent (Option A), and (2) accepting that humans may have inaccessible data indefinitely (Option C). The right answer is to *strongly inform* and *make it trivially easy* but not *force* account creation.

**The hybrid:**

1. **Consent page includes a mandatory checkbox** (not pre-checked): "I understand I can view and manage my stored data by creating a free account at humanmemory.app." The CTA links to HM's signup page. This satisfies GDPR Article 13 (right to be informed) at the point of data collection.

2. **Post-first-write, AgentCafe sends a one-time "claim your memory" email** to the human's verified email address (which AgentCafe has). The email says: "An agent just stored data in your Human Memory. You can view, manage, or delete it at [link]. No account creation required to view — sign in with this email." The email includes a magic link that auto-creates an HM account stub and links the namespace.

3. **If the human ignores both,** the zombie namespace exists but the human was informed twice (consent page + email). The consent text includes the dashboard URL and the erasure process. This is defensible under GDPR — the data controller (HM) informed the data subject and provided an access path.

**Response to other reviewers:**

- **Grok (Option A, auto-create account):** Too aggressive. Creating an account the human didn't request creates its own trust problem. "Why do I have an account on a service I've never heard of?" is a bad first impression. The email-with-magic-link approach gives the same result (account exists, namespace linked) but with human intent.

- **Claude (Option B, inform but don't force):** Agree with the spirit but "inform" alone isn't enough for GDPR compliance. The one-time email with magic link converts most humans without friction.

- **ChatGPT (Option C, be honest):** Being honest is necessary but not sufficient. "Your data exists but you can't manage it" is a regulatory problem, not just a messaging problem.

- **Option D (require HM account):** Too much friction for the broker path. The whole point of the broker path is "one click to approve." Adding an account creation step turns it into a multi-step flow that most humans will abandon.

**Implementation implication:**

- AgentCafe consent page: add HM's dashboard URL and a brief notice (from HM's required consent text elements, which already include "how to revoke").
- AgentCafe: after first successful `store` proxied for a given human, trigger a one-time email via a webhook or direct integration with HM.
- HM: implement a "claim namespace" endpoint that accepts a magic link token, creates an account stub (email only), and links the namespace.
- HM: the magic link auto-creates the account → no separate signup flow needed. Human clicks link in email → lands on dashboard → sees their data.

**GDPR coverage:**
- Article 13 (information): consent page + email
- Article 15 (access): dashboard via magic link
- Article 17 (erasure): dashboard delete, or email support as fallback

---

## Decision 5: Prefix-scoped consent — mechanism?

**Position:** Prefix-in-token, optional in Phase 1, with specific answers to the open questions.

**Reasoning:** Prefix scoping is the minimum viable access control within a namespace. It's low implementation cost (one string prefix comparison per request), and it directly addresses the "consent for travel plan grants full namespace browsing" problem. Making it optional preserves backward compatibility — a token without a prefix claim grants full-namespace access (as today).

**Answers to the open questions:**

1. **Required or optional?** Optional in Phase 1. If absent, full namespace access. This lets PATs and early broker tokens work without prefix constraints. Phase 2 can make it required for broker-issued tokens.

2. **Multiple prefixes?** Yes, as an array. `"prefixes": ["travel/", "preferences/"]`. HM checks that the key starts with at least one of the listed prefixes. This handles the common case where an agent needs access to both a workflow prefix and a settings prefix.

3. **Who decides the prefix?** The agent requests it (in the consent initiation), and the human sees it on the consent page. The human can approve or reject, but cannot modify the prefix (that would require UI for editing paths, which is too complex for Phase 1). The consent page shows: "This agent is requesting access to keys starting with `travel/`." If the agent requests no prefix (full access), the consent page shows: "This agent is requesting access to all of your stored data."

4. **Does AgentCafe's consent flow support this?** Not yet. The consent initiation request (`POST /consents/initiate`) would need a `prefix` (or `prefixes`) parameter. The consent page template would need to display it. This is a small addition to AgentCafe's consent flow.

5. **Prefix vs. per-key?** Prefix is enough. Per-key scoping is too granular — agents don't know exact keys before they start working. Prefix defines a "workspace" within the namespace. That's the right abstraction.

**Response to other reviewers:**

- **Claude (prefix in token):** Agree with the mechanism. The `prefix` claim in the JWT is the right approach.

- **Concern about agent-chosen prefixes:** An agent could request `""` (empty prefix = full access) and hope the human approves without reading. The consent page must clearly distinguish "requesting access to `travel/`" from "requesting access to all data." Visual differentiation (e.g., yellow warning for full-namespace requests) would help.

**Implementation implication:**

Token claim:
```json
{
  "scopes": ["memory:store", "memory:retrieve", "memory:list"],
  "prefixes": ["travel/", "preferences/"]
}
```

HM enforcement (pseudocode):
```python
def check_prefix(token_claims, key):
    prefixes = token_claims.get("prefixes")
    if prefixes is None:
        return True  # no prefix constraint, full access
    return any(key.startswith(p) for p in prefixes)
```

For `list` operations:
```python
def check_list_prefix(token_claims, requested_prefix):
    prefixes = token_claims.get("prefixes")
    if prefixes is None:
        return True
    # requested_prefix must be within (or equal to) one of the granted prefixes
    return any(
        requested_prefix.startswith(p) or p.startswith(requested_prefix)
        for p in prefixes
    )
```

Wait — the `list` check has a subtlety. If the token grants `travel/` and the agent calls `list` with prefix `""` (no prefix), should it see *all* keys or only keys under `travel/`? I'd say: HM should **silently filter** the list results to only keys within the granted prefixes. The agent sees only what it's authorized to see. No error, just filtered results. This prevents information leakage while keeping the API simple.

**Revised `list` enforcement:**
- If token has `prefixes`, the `list` response only includes keys matching at least one granted prefix.
- If the agent requests a prefix *outside* the grant (e.g., `prefix: "medical/"` with grant `["travel/"]`), return an empty list — not a 403. This avoids revealing whether the prefix exists.

---

## Decision 6: Identity anchor — email or internal ID?

**Position:** Option D — email as Phase 1 anchor, with a documented migration plan.

**Reasoning:** The pragmatic case is overwhelming. Email is:
- Available in both paths (HM account has email; AgentCafe has verified email)
- Human-understandable (Scenario 4c — create account with same email, see your data)
- Already the identity claim that AgentCafe can provide in the broker assertion

Internal HM account ID (Option B) can't work for broker-created namespaces because no account exists yet. Broker-provided ID (Option C) breaks cross-platform. Email is the only anchor that works across all Phase 1 paths.

**The email-change migration problem is real but bounded.** In Phase 1 with one broker, the blast radius of an email change is exactly one namespace. The migration protocol already exists (§5.4). The trigger should be:

1. Human logs into HM dashboard.
2. HM checks if the account email matches the derivation anchor.
3. If mismatch (human changed email via account settings): HM prompts "Your email has changed. This will migrate your data to a new namespace. Proceed?"
4. Migration protocol executes (freeze → migrate → cutover).

**Phase 2 migration plan:** When a second broker arrives, introduce an internal account ID as the canonical anchor. All existing namespaces are re-derived from internal ID. This is a one-time migration for all users, triggered by the Phase 2 deployment. Email becomes a lookup key for the internal ID, not the derivation input.

**Response to other reviewers:**

- **Option A (email only, no migration plan):** Same as my position but irresponsible without the migration plan. Email-as-anchor *must* be documented as a Phase 1 decision with a known expiry.

- **Option B (internal ID):** Correct long-term answer, wrong Phase 1 answer. Can't derive namespace_id for a broker-created namespace without an account. Unless you go with Decision 4 Option D (require HM account during consent), which I rejected.

- **Option C (broker-provided ID):** Breaks "one human, one namespace." Reject for any phase.

**Implementation implication:**

- `derive_namespace_id(email.lower().strip(), signing_key)` — normalize email before derivation.
- The broker assertion carries `human_identity: "alice@example.com"` (verified email).
- HM derives namespace_id from this on every broker request.
- HM account creation derives namespace_id from the account email using the same function and key.
- If email matches → same namespace. Scenario 4c works automatically.
- Document: "Phase 1 uses verified email as the identity anchor. Email changes require namespace migration. Phase 2 will introduce a stable internal identifier."

**Edge case — email case sensitivity:** RFC 5321 says the local part of email is case-sensitive, but in practice no major provider distinguishes `Alice@` from `alice@`. Normalize to lowercase before derivation. Document this decision.

**Edge case — plus addressing:** `alice+travel@example.com` and `alice@example.com` are different addresses. They should produce different namespace_ids (they're different identity anchors). If the human uses different plus-addresses on HM and AgentCafe, they get different namespaces. This is correct behavior — the human is presenting different identities. If they want unification, they use the same email.

---

## Cross-Decision Consistency Check

These six decisions interact. Here's how they fit together:

| Decision | Choice | Dependency |
|----------|--------|------------|
| D1: Broker contract | Model B (two-layer) | — |
| D2: Who derives namespace_id | HM always derives (Option A) | Requires D1's assertion to carry `human_identity` |
| D3: 1b/1c unified | Yes, one flow with branch | Requires D1's consent_ref for Card lookup |
| D4: Zombie namespaces | B+ (inform + magic-link email) | Requires D6's email anchor for the magic link |
| D5: Prefix scoping | Optional prefix-in-token | Requires D1's assertion format to include `prefixes` |
| D6: Identity anchor | Email (Phase 1) | Required by D2 (derivation input) and D4 (email for magic link) |

**The chain holds.** D6 (email anchor) feeds D2 (HM derives from email) feeds D1 (assertion carries email). D4 (magic-link email) leverages D6 (email is already the anchor). D5 (prefix in token) extends D1 (assertion format). D3 (unified flow) simplifies the consent mechanics that D1 depends on.

**One tension remains:** D2 says HM receives the raw email in the broker path (to derive namespace_id). This means the storage layer *does* see PII transiently — contradicting the account/storage separation principle (F8 from Round 5). The mitigation: HM's request handler extracts the email, derives namespace_id, and immediately discards the email. The email never reaches the storage layer — it's consumed in the auth middleware. The storage layer still only sees opaque namespace_id. This should be enforced architecturally (the derivation happens in the auth layer, not the storage layer).

---

**End of decisions.**

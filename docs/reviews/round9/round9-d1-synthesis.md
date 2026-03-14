# Human Memory — Round 9 D1 Synthesis

**Date:** March 11, 2026
**From:** Claude (Cascade) — synthesizing Grok, ChatGPT, Cascade (Windsurf), and Claude Round 9 responses
**Purpose:** Final decision record for D1 (Broker/Gateway Contract). All four reviewers accept all 6 resolutions. Supersedes Round 8 D1.
**Status:** ✅ **All 6 questions resolved unanimously.**

---

## What Changed from Round 8

Round 8 framed D1 as "Broker Assertion Contract — Model B." Round 9 reframes it as **"Passport Presentation Contract"** based on two non-negotiable properties of AgentCafe:

1. **AC is a gateway.** The agent never talks to HM directly. All communication is proxied through AC.
2. **AC is a consent authority.** AC verifies that a specific human granted a specific agent authority to act on their behalf, encoded in the agent's passport.

This reframing eliminates three Round 8 compromises:
- **D6 (email as identity anchor)** → replaced by HM internal UUID, assigned at account creation
- **D4 (zombie namespaces)** → eliminated by account creation as part of the D1 contract
- **D2 (namespace derivation / HMAC key management)** → collapsed; namespace = HM account UUID

---

## Score Card

| Question | Grok | ChatGPT | Cascade-W | Claude | Status |
|----------|------|---------|-----------|--------|--------|
| Q1: Validation change | Rename only | Rename only | Rename only | Rename only | ✅ Unanimous |
| Q2: Linking token | HM-issued, 60s JWT | HM-issued, short-lived | HM-issued, 5min | HM-issued, one-time | ✅ Unanimous |
| Q3: Account ID vs token | ID sufficient | ID + per-request artifact | ID sufficient | ID + per-request artifact | ✅ Unanimous |
| Q4: New-user identity | Claude's hybrid | Claude's hybrid + trust docs | Claude's hybrid + consent language | Hybrid (tiebreaker) | ✅ Unanimous |
| Q5: Per-request signatures | Required | Required | Required | Required | ✅ Unanimous |
| Q6: Revocation | Push + callback | Push + deny state | Push + cache | Push + deny state | ✅ Unanimous |

---

## Q1: Does Passport-Presentation Change HM's Validation Steps?

### Resolution: No. Conceptual rename, not a protocol change.

HM still validates:
1. Service credential (is this AC?)
2. Passport signature + expiry + audience
3. Scopes cover the requested operation
4. Account ID maps to a real namespace

The semantic improvement: HM is validating a **human's authorization grant** (verified by AC during consent), not a **broker's assertion**. This matters for audit trails, error messages, and developer mental models. It does not add or remove validation steps.

**Important clarification (ChatGPT + Cascade-W):** The passport is the *human's authorization grant to the agent*, not "the agent's credential." AC holds and presents it because AC is the gateway. The trust chain still runs through AC — HM must trust that AC is presenting the passport faithfully. At the **trust layer**, HM must always know it is processing proxied authority. At the **application layer**, account handling can look normal after linking.

---

## Q2: Linking Token for Existing HM Users

### Resolution: HM-issued, single-use, short-lived JWT.

During consent, if the human has an existing HM account, AC redirects them to HM's login page. The human authenticates with HM. HM issues a linking token back to AC.

**Token spec (Grok + Cascade-W hybrid):**
```json
{
  "iss": "human-memory",
  "aud": "agentcafe",
  "sub": "hm_abc123",
  "consent_ref": "cons_789",
  "exp": "<60 seconds from iat>",
  "iat": "<issuance time>",
  "jti": "<single-use nonce>"
}
```

**Properties:**
- **Identity binding only** — no scopes, no permissions (Cascade-W)
- **Signed by HM's private key** — AC never sees the signing key
- **Single-use** — HM tracks consumed `jti` values for the TTL window
- **Audience-bound** — only valid when presented by AC
- **Burned after use** — on first proxied request, HM validates and permanently records the account association

**Validation on first proxied request:** HM checks signature → `jti` not consumed → `consent_ref` matches passport → on success, records account_id mapping, marks `jti` consumed.

---

## Q3: Account Identifier vs. HM-Issued Token

### Resolution: Account ID in per-request signed artifact. No separate HM token.

AC stores the HM account ID as part of the passport's HM section:
- **HM account ID:** `hm_abc123`
- **Scopes:** `[memory:store, memory:retrieve]`
- **Prefixes:** `["travel/"]`

On every proxied request, AC wraps this in a **per-request signed artifact** (see Q5). HM receives:
1. AC's service credential (proves "I am AgentCafe")
2. Per-request signed artifact containing account_id + scopes + prefixes + operation details

No long-lived HM token is issued to AC. This avoids creating a parallel token world with its own rotation and revocation surface (ChatGPT + Cascade-W). AC's service credential authenticates the channel; the per-request artifact authenticates the specific action.

**Multi-broker note (Cascade-W):** If HM ever onboards a second broker, the account ID alone becomes unsafe — two brokers would hold the same ID. At that point, HM should issue per-broker, per-human tokens. This is noted for future design but not needed for a single-broker architecture.

---

## Q4: New-User Identity Binding

### Resolution: Claude's three-path hybrid, with two conditions.

**The three paths (HM's account-binding endpoint handles all three atomically):**

| Path | Trigger | Flow |
|------|---------|------|
| **1. New user** | Email not in HM | HM creates account, assigns UUID, sends welcome email. Account recorded as `identity_binding: broker_delegated`. |
| **2. Email collision** | Email already in HM | HM silently redirects to linking flow. Human must authenticate with HM. No blind creation. |
| **3. Self-identified existing user** | Human says "I have an account" during consent | AC redirects to HM login. Standard OAuth-style linking. |

**Condition 1 — Trust boundary documentation (ChatGPT):**
The design must explicitly state that Path 1 (new-user creation) treats broker-created onboarding as **delegated initial identity proofing by AC**, not HM independently verifying the human. HM records `identity_binding: broker_delegated` vs. `identity_binding: hm_native` on the account. This matters for audit, future trust decisions, and honesty about the system's security properties.

**Condition 2 — Consent page language (Cascade-W):**
The consent page must explain the dashboard implications: *"A Human Memory account will be created for you. You'll receive an email to set up direct access to your memory dashboard."* The human must understand that clicking the welcome email is how they get independent dashboard access, not optional housekeeping.

**Why this resolution is correct:**
- For genuinely new users, HM cannot authenticate against non-existent credentials. AC's verified email is the only identity proof available. Forcing an HM signup page would add friction without cryptographic gain — the human would just be confirming the same email AC already verified (Claude's tiebreaker argument).
- ChatGPT's principle ("HM must own identity binding") is fully satisfied for existing users via the linking flow (Path 2 and 3).
- The idempotency check (Path 2) is the critical safety net — it prevents duplicate accounts and catches the case where the human doesn't know they already have an HM account.
- The UX improvement (Cascade-W, Step 5): Rather than asking the human "Do you have an HM account?", AC should always redirect to HM's login/signup page, which detects existing accounts by email and routes accordingly.

**Account-creation endpoint spec (to be detailed in Passport Contract):**
- **AC sends:** verified email + consent_ref
- **HM returns:** account_id (UUID) — either newly created or existing (after auth)
- **Idempotency:** email exists → force linking flow
- **Welcome email trigger:** on new account creation, immediately

---

## Q5: Per-Request Signatures

### Resolution: Required in the end-state contract.

On every proxied request, AC wraps the passport claims in a per-request signature covering:
- The full passport HM section (account_id, scopes, prefixes)
- The specific operation (store / retrieve / list / delete)
- The target key or prefix
- Timestamp
- Nonce (jti)

HM verifies this wrapper signature before accepting the request.

**Why this is required (ChatGPT):** A short-lived JWT with jti provides freshness but authorizes *any* operation within its scopes for its entire TTL. A per-request signature binds authorization to the **exact action at the exact moment**. This:
- Makes replay impossible regardless of TTL
- Narrows blast radius if a token is intercepted
- Eliminates server-side jti tracking (the nonce is operation-scoped)

**The per-request artifact schema is the next artifact to specify** (ChatGPT + Grok). This is the real center of D1.

---

## Q6: Revocation

### Resolution: AC pushes revocation events to HM. HM maintains deny state.

**End-state flow:**
1. Human revokes consent on AC.
2. AC immediately calls HM's `POST /auth/revoke` (service-credential protected) with `{ "account_id", "consent_ref" }`.
3. HM adds the `consent_ref` to its permanent revocation set.
4. Any future request referencing that `consent_ref` is rejected, even if the presented artifact has not expired.

**Backstop:** Short passport TTL (max 60 min) as safety net if push delivery fails. **Not** a per-request callback to AC's revocation endpoint — that couples HM's runtime availability to AC's uptime too tightly (Cascade-W pushback on Grok).

**Periodic reconciliation (ChatGPT refinement):** For defense-in-depth, HM may periodically reconcile its revocation set against AC (e.g., batch check every N minutes) rather than relying solely on push delivery. This catches missed pushes without per-request latency.

---

## Decisions Eliminated by Construction

| Round 8 Decision | Status | Why |
|---|---|---|
| **D2: Namespace derivation** | Eliminated | Namespace = HM internal UUID, assigned at account creation. No HMAC, no derivation, no key management. |
| **D4: Zombie namespaces** | Eliminated (merged into D1) | Account creation is part of the D1 contract. Every namespace has an account from birth. "Unclaimed accounts" (waiting for welcome-email click) replace "zombie namespaces." |
| **D6: Identity anchor** | Eliminated | HM internal UUID is the anchor. Email is a contact handle and linking key, not the identity anchor. |

Each should receive a short confirmation document (as planned in the Round 9 doc), but no new design decisions are needed.

---

## Remaining Artifacts to Produce

1. **Per-request AC authorization artifact schema** — exact claims, signature format, validation steps. This is the real center of D1. (ChatGPT: "lock next")
2. **Account-creation endpoint spec** — what AC sends, what HM returns, idempotency behavior, welcome email trigger. (Cascade-W: "half-page addition")
3. **Revocation push endpoint spec** — `POST /auth/revoke` contract. (Grok: concrete spec exists)
4. **D2/D4/D6 confirmation docs** — short documents confirming each is eliminated by the D1 contract.
5. **Failure modes addendum** — linking token expiry, HM down during redirect, two HM accounts with different emails, duplicate-email creation attempt. (Cascade-W: "the checklist we should paste into the contract spec")

---

## Summary

Round 9 D1 replaces Round 8's "Broker Assertion Contract (Model B)" with the **"Passport Presentation Contract"** — grounded in AC's actual architecture as gateway and consent authority. The six questions are resolved unanimously:

1. Validation mechanics unchanged; semantic model improved.
2. HM-issued linking token for existing users.
3. Account ID in per-request signed artifact; no separate HM token.
4. Three-path hybrid for new-user binding with trust-boundary documentation and consent-page language.
5. Per-request signatures required.
6. Push revocation with HM deny state.

D2, D4, and D6 are eliminated by construction. The next artifact is the 2-page Passport Contract spec.

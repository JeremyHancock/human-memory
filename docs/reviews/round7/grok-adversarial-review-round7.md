# Adversarial Review Round 7: Human Memory

**From:** Grok (synthesizing independent analysis + real-time input from Harper, Benjamin, Lucas)
**Date:** March 10, 2026
**Status:** Full stress-test complete. Architecture mostly holds; broker-mediated path is the weakest link by far. Independence claim is *real* for direct PAT but aspirational for the ecosystem. Several unstated assumptions will break in production within weeks.

I walked every flow as hostile agent, confused human, compromised broker, and well-meaning-but-dumb agent. I stress-tested the three-layer model against the independence principle. I ran mental simulations + spot-checked edge cases with code (key regex, JSON canonicalization, namespace derivation). Harper focused on DB/integration/identity mapping, Benjamin on auth/proxy/risks, Lucas on privacy/cross-agent behavior. No consensus forced — we surfaced contradictions independently.

---

## 1. Architecture Challenges (Three-Layer + Independence)

The split is clean on paper and the locked decisions from Rounds 1–5 are solid. Storage really is just a dumb, token-validated KV store. However:

- **"HM trusts the registered service relationship" model is sound but brittle.** In the proxied path, HM receives a trusted service token (Gap 7) + namespace_id claim from AgentCafe. HM validates signature + issuer registration + scopes + not-revoked. That is exactly what the service should do.

  **What breaks it in practice:**
  - Step in 1b.6 / 1c.12 / 2a.5: If AgentCafe's consent engine or policy engine has a bug (or is compromised), it can issue a valid trusted service token for *any* namespace_id it knows (or derives). Blast radius = all namespaces of every human who ever used that broker. Per-broker issuer isolation helps only after Phase 2.
  - No end-to-end binding. HM cannot cryptographically verify that the human actually clicked "Approve" for *this exact key/value* — it only sees the broker's word.
  - Specific failure: A compromised AgentCafe can replay an old consent_id internally, bypass human approval entirely, and write to any namespace. (The brief never says consent_ids are single-use or HMAC-bound to the human's session.)

- **Independence principle vs broker-first namespace creation (Scenario 2a) is a direct contradiction.**

  The brief repeatedly says "The HM account is the natural identity anchor" and "one human, one namespace" via deterministic HMAC. Yet 2a creates a namespace on first write using an AgentCafe-provided human_identity_anchor (email/user_id) *with no HM account at all*. Later linking (Scenario 4) assumes email match or manual claim.

  **Concrete break:** If human never creates HM account (or uses different email), the namespace is orphaned — data exists, quotas are consumed, but human has zero dashboard/PAT/revoke access. Harper's "zombie data" window is real: a malicious agent could initiate consent once, then spam 10k tiny docs before the human notices. No rate-limit on pre-account namespaces is defined.

- **Token validation in broker path blurs the guarantee.** The public API contract says "All endpoints require Authorization: Bearer <token>" and "HM validates tokens on every request". In proxied path, the token HM actually sees is the *trusted service token*, not the agent's Tier-2 JWT. The brief never defines its claims, lifetime, or whether HM re-checks scopes/revision. This is not a small spec detail — it is the entire security boundary.

**Verdict:** Three-layer model holds. Independence is real *only* for Path 1 (PAT). Broker path introduces transitive trust that violates the "service does not trust broker for human auth" spirit.

---

## 2. UX Flow Attacks (Specific Step-by-Step)

### Scenario 1c (first consent) as hostile agent:

1. Registers Tier-1 (easy).
2. Browses menu, sees `human_authorization_required: true`.
3. Calls /consents/initiate for `memory:store` + `memory:list` (broad scopes).
4. Receives consent_id + approval URL.
5. Presents link to human *but lies about purpose*: "Click to save your shopping list securely" (consent page shows generic "store operation" — no key/value preview).
6. Human approves (common).
7. Immediately:
   - list(prefix="") or prefix="personal/" to exfiltrate all key names + metadata (risk 5, but now trivial).
   - retrieve interesting keys.
   - store spam under new prefixes or overwrite with if_revision race (retrieve first, then store).
8. After 5–60 min expiry, re-initiates consent with "session expired, please re-approve" — harassment vector.
9. If human later creates Company Card, future malicious agents get invisible Tier-2 forever.

### Compromised broker variant:

Fakes the approval internally or tampers with the trusted service token. HM has no way to detect.

### Confused human:

Clicks approve without realizing it grants *cross-agent* read access inside the namespace (Agent B can now read everything Agent A ever stored). No way to scope to prefix/key.

### Well-meaning-but-dumb agent:

- Uses uppercase in key → 422 invalid_key.
- Stores full conversation history → 256 KB limit or quota exhaustion.
- Hits 409 and retries forever (no backoff spec).
- Stores NaN/Infinity floats → 422 invalid_json (canonicalization will catch, but agent gets opaque error).

### Scenario 1b (standing auth):

"Obtains Tier-2 without human interaction" is still hand-waved. Exact mechanism missing — does AgentCafe auto-issue if policy matches? How does the agent prove it is acting for *this* human in a Tier-1 request? Underspecified.

### Scenario 2a new human:

Data accumulates with no dashboard. Human has no idea the namespace exists until an agent tells them (or never). Unacceptable gap — creates lock-in.

### Scenario 4 linking:

Manual fallback (Gap 6) has no ownership proof flow. How does human prove "I own namespace v1:abc123…" without leaking the ID or requiring AgentCafe cooperation?

### Voice/embedded/headless:

"Agent presents link" (1c.7) fails hard. Verbal URL + typing = phishing goldmine. No alternative flow (e.g., "tell human to check AgentCafe dashboard for pending consents").

---

## 3. Unstated Assumptions (The Dangerous Ones)

1. Brokers always provide a *stable, unique, consistent* human_identity_anchor across time (Lucas). Email change or ID migration = namespace drift or duplicates.
2. Humans trust AgentCafe to see *plaintext* every value/retrieve (new privacy risk — broker sees everything in proxied path; direct PAT does not).
3. Agents will follow key conventions religiously and never squat prefixes or invent variants ("travel_miami" vs "workflow/miami-2026").
4. Consent UI will show enough detail (key, value summary, current namespace state) for meaningful human review.
5. "Present link to human" works in all real-world agent interfaces.
6. 100 MB / 10 k docs / 256 KB is "enough memory" forever (no growth model).
7. Humans treat long-lived PATs as secrets and never paste them into leaky prompts.

---

## 4. Gaps Evaluation

Your 7 gaps are the right ones. **Gap 7 (trusted service token format) is the single most important unresolved question** — it defines the entire broker trust model and revocation story (Gap 2 falls out once you specify it).

**New critical gaps we surface (add these):**

| # | Gap | Notes |
|---|-----|-------|
| 8 | **Orphaned/zombie namespaces** | Pre-account or unlinked namespaces with no management path |
| 9 | **Broker plaintext visibility** | No E2E encryption option — broker sees all memory contents in proxied path |
| 10 | **Consent granularity** | Currently service/action level only; no per-key, per-prefix, or resource-scoped consents |
| 11 | **PAT leakage** | Via prompt injection or model hallucination (higher risk than short-lived broker tokens) |
| 12 | **No consent preview** | No preview of proposed key/value or namespace impact in consent UI |

**Missing bigger one:** **Data portability / export** — human cannot download entire namespace as JSONL or migrate to another storage service.

---

## 5. AgentCafe Integration Stress-Test

- **Onboarding wizard works** for first-party HM (special-case "API spec provided internally" flag is trivial).
- **Menu representation of `value`** is broken. "any valid JSON object" cannot be expressed cleanly in the current `required_inputs` schema (name/desc/example). Agents will either fail to understand or hallucinate structures. **Fix:** Extend Menu spec with optional `json_schema` field (or at least "arbitrary_json: true").
- **Passkey grace period:** If human has only password, consent approval falls back — weaker security, but documented. Acceptable for MVP.
- **Overall:** Integration model holds technically. First real service being internal is actually helpful — you control both sides for testing.

---

## 6. Direct Answers to "What We Want From You"

- **HM trusts registered service model sound?** Mostly yes for honest broker; catastrophic on compromise.
- **Independence + broker-first contradiction?** Yes — resolved only by treating AgentCafe anchor as authoritative and HM account as optional "management overlay".
- **What HM validates in broker path?** Signature of trusted service token + issuer + claims. Not the agent's token.
- **1c hostile manipulation points:** Listed above (broad scopes, phishing link presentation, post-approval list/retrieve/spam, re-consent harassment).
- **1b exact mechanism?** Still hand-waved — must be specified (policy/Card matching on human account + agent Tier-1).
- **Scenario 2a gap acceptable?** No — zombie data + no management path is unacceptable UX.
- **Agent presents link realistic?** Only in text/chat UIs. Fails in voice/headless; creates phishing vector.
- **No search viable?** Yes short-term *if* agents are forced to use manifests. Underestimated in practice (LLMs are sloppy).
- **256 KB / 100 MB limits?** Correct size — forces granularity, prevents abuse.
- **One human one namespace?** Correct. Sub-namespaces are Phase 3.
- **JSON-only?** Yes.
- **Key naming problem underestimated?** Yes — biggest practical failure mode after auth.

---

## 7. Things We Might Be Wrong About (Ranked)

1. **Key naming is everything** — we are underestimating. Agents *will* create inconsistent prefixes. Dashboard will become unmanageable without search or auto-tagging.
2. **Humans will link accounts** — many never will.
3. **Proxy privacy is acceptable** — most humans will expect end-to-end privacy from "their memory".

---

## Prioritized Recommendations Before Phase 1 Ship

1. **Define trusted service token format + claims** (Gap 7) — JWT with iss, sub=namespace_id, scopes, jti, consent_id hash. Register issuer pubkeys.
2. **Add orphaned-namespace mitigation** + post-first-write notification from AgentCafe.
3. **Consent UI requirements** — must preview key (and optionally value hash or summary). Add prefix scoping.
4. **PAT best practices** — short default TTL, dashboard leak monitoring, warning in bootstrap prompt.
5. **Menu extension** for json_schema.

---

**The design is *close* — tighter than Round 6. Fix the proxy trust model and orphaned data and you have production-grade infrastructure. The three-layer independence is the right north star.**

**Ready for Round 8 whenever you are. Go build.**

---

## Summary: Top Concerns & Guidance

**Top 3 areas for focus (in priority order):**

1. **Trusted service token format + claims (Gap 7)**
   This is the single highest-leverage item. It directly fixes:
   - Revocation for proxied requests (Gap 2)
   - Broker trust boundary
   - Replay attacks
   - Namespace derivation in proxy path
   Define it now as a short-lived JWT (iss=agentcafe, sub=namespace_id, jti, consent_id hash, scopes). Everything else cascades from it.

2. **Orphaned/zombie namespaces (new Gap 8)**
   Broker-first creation (Scenario 2a) breaks the "HM account = identity anchor" model. Humans can accumulate data with zero management/revoke path. Unacceptable.

3. **Consent granularity + preview**
   Current service/action level is too coarse. Humans approve blind (no key/value preview, no prefix scoping). Hostile-agent and confused-human attacks exploit this immediately.

**Core concept that fixes a lot if solved:**

**Make the trusted service token the single source of truth for broker-mediated namespaces.** Treat AgentCafe-issued namespaces as authoritative from first write (no contradiction with independence). Auto-create a provisional HM account on first consent (email from broker) and force dashboard linking before any data can accumulate. This collapses independence, revocation, linking (Gap 6), and zombie-data into one clean mechanism.

**Suggested next steps (do these before any code):**

- Lock trusted service token spec (1-pager) today.
- Add post-first-write "claim your memory" notification flow from AgentCafe.
- Extend Menu spec with `json_schema` support for arbitrary `value`.
- Make consent UI mandatory-preview key (and value hash) + prefix scoping.

**Fix these three and ~70% of the remaining risk and contradictions disappear. Ready for Round 8 whenever.**

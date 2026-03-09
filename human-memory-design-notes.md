# Human Memory Service — Design Review Notes

**Purpose:** Track the adversarial review process across Grok, ChatGPT, and Claude.
**Updated:** March 8, 2026

---

## Round 1: Adversarial Questions (Grok + ChatGPT)

### Questions Received
Both independently converged on the same pressure points — strong signal that these are the real gaps.

### Confirmed Blindspots (must fix before code)

| # | Gap | Raised by | Status |
|---|-----|-----------|--------|
| 1 | **Subject-ID migration story** — no plan for key rotation or algorithm change | Grok Q2 | Needs doc section |
| 2 | **Trust boundary honesty** — MVP trusts caller completely; doc implies service provides safety it doesn't | ChatGPT Q4, Grok Q6 | Needs rewrite of §5 |
| 3 | **Caller identity in auth + audit** — needs `caller_id` even for single-caller MVP | ChatGPT Q25, Grok Q5 | Needs addition to §6.8 + §4 |
| 4 | **Consent enforcement is aspirational** — doc should distinguish declared vs enforced | Grok Q8-9 | Needs rewrite of §5 |
| 5 | **List risk level is underestimated** — key names are sensitive metadata | ChatGPT Q17-18 | Needs update in §4.3, §5.1, §12 |
| 6 | **Delete may not belong in agent-facing MVP** — human/admin-only is cleaner | ChatGPT Q15 | New open question |
| 7 | **Search deferred from MVP** — search changes product from retrieval to discovery | ChatGPT Q19-20 | Resolves OQ-1: defer |
| 8 | **Data-loss posture needs explicit statement** — "daily snapshots" is not a design decision | ChatGPT Q22 | Needs addition to §6 |
| 9 | **Multi-caller namespace limitation** — namespaces are caller-relative, not human-global | ChatGPT Q8 | Needs new "Known Limitations" section |
| 10 | **JSON canonicalization on ingest** — must re-serialize on receipt, not trust caller's form | Grok Q11 | Needs spec in §6.3 |
| 11 | **Key examples needed** — agents need good/bad examples in the doc | Grok Q10 | Needs addition to §4.6 |
| 12 | **Revocation semantics** — what it does and doesn't do (can't un-retrieve) | ChatGPT Q28 | Needs addition to §5.2 |
| 13 | **Volume estimates** — grounds the technical choices | ChatGPT Q23 | Needs addition to §6 |

### Design Decisions Triggered by Round 1

| Decision | Old position | New position | Reasoning |
|----------|-------------|-------------|-----------|
| OQ-1: FTS5 search in MVP | Open | **Defer** | Search changes product from retrieval to discovery. Exfiltration surface too large for MVP. |
| OQ-new: Delete in agent API | Included (high-risk) | **Open — consider human/admin-only** | If delete always needs per-action consent, why not make it human-only? Cleaner trust model. |
| List risk level | Low | **Medium** | Key names themselves are sensitive metadata. |
| Consent enforcement | Implied | **Explicitly aspirational in MVP** | Service declares requirements; caller enforces. Consent tokens are the post-MVP upgrade. |

### Strong Questions We Haven't Fully Answered Yet

These may surface more issues in Round 2:

- **ChatGPT: "Is this a dumb store or a contractually meaningful memory system?"** — We said "dumb store with consent semantics" but this tension isn't resolved. If it's dumb, why consent opinions? If it's meaningful, why no provenance/tags/schema?
- **ChatGPT: "What makes this 'human-owned' in a way users can feel?"** — MVP answer is revocation + dashboard visibility. But exportability and portability are not MVP. Is that enough?
- **ChatGPT: "What is the migration story if early integrators store sloppy keys and garbage?"** — No answer yet. Namespace cleanup tooling is future but early chaos may be permanent.
- **Grok Q14: FTS5 value_text extraction algorithm** — Deferred with search, but still relevant if search comes back.
- **Grok Q20: 1-byte document flooding attack** — Quota is byte-based, not document-count-based. An attacker could create millions of tiny documents. Need a document count limit.
- **Grok Q21: Audit log physical location and access** — Not specified.

---

## Round 2: Attack on Answers

### Key Convergence Points (both independently agree)

1. **Delete should be removed from agent-facing API in MVP.** Grok says lock it now. ChatGPT says remove it unless there's a concrete near-term workflow that needs it.
2. **The doc should describe what we're building, not the aspiration.** ChatGPT's sharpest question: "Do you want the doc to describe the final aspiration, or the thing you are actually about to build?" Answer: what we're building.
3. **Trust boundary must be explicitly split: platform guarantees vs service guarantees.** ChatGPT calls the current state "security theater" if we don't split them.
4. **"Human-owned" framing is too strong for MVP.** ChatGPT: "Does the human own the namespace, or does the platform own a namespace associated with the human?" Honest answer for MVP: the second.
5. **Data-loss posture needs to match the product language.** If we accept data loss, don't call it "durable memory" without qualification.

### New Blindspots from Round 2

| # | Gap | Raised by | Status |
|---|-----|-----------|--------|
| 14 | **Platform vs service guarantee split** — doc mixes what the service guarantees with what the platform promises | ChatGPT R2 | Must add |
| 15 | **Key design double-duty** — keys are both identifiers and summaries; list safety depends on which | ChatGPT R2 | Needs doc guidance |
| 16 | **Without search, key strategy is central** — agents need to know how to find things via keys alone | ChatGPT R2 | Needs doc section |
| 17 | **Producer metadata on writes** — optional `producer` field for dashboard explainability | ChatGPT R2 | Consider for API |
| 18 | **Subject-ID migration cutover protocol** — endpoint alone isn't enough, need freeze/migrate/thaw | ChatGPT R2 | Needs spec |
| 19 | **Document count limit** — byte quota alone allows millions of tiny docs | Grok R1 Q20 | Must add |
| 20 | **Namespace freeze admin endpoint** — safety net for proxy compromise | Grok R2 OQ-3 | Consider |
| 21 | **Recommend small documents + manifest pattern** — prevent ever-growing blobs agents stomp on | ChatGPT R2 | Needs doc guidance |

### Grok's Direct Questions (need answers)

A. Remove `/memory/delete` from public API in MVP? **→ YES**
B. 1-hour RPO + WAL-to-object-storage? **→ YES** (tighter than our 24h answer)
C. Add `X-Consent-Token` header placeholder now? **→ YES** (zero cost, future-proofs API)
D. Draft revised sections as diff? **→ YES, but Claude will draft since we have the file**

### ChatGPT's Reframing (accept or reject)

"What you seem to actually have is: a standalone storage service behind AgentCafe, with human-facing governance at the platform layer, for durable workflow artifacts across sessions and agents within that platform, with exact-key retrieval, prefix browsing, and strong future paths toward harder guarantees."

**→ ACCEPT. This is the truthful description of MVP. The doc should say this.**

### Design Decisions Triggered by Round 2

| Decision | Old position | New position | Reasoning |
|----------|-------------|-------------|-----------|
| Delete in agent API | Open question | **Removed from MVP** | Both adversaries agree. No concrete workflow needs it. |
| Product framing | "Human-owned persistent state for agents" | **"Platform-governed persistent state for agents, with human-facing controls"** for MVP | ChatGPT's reframing is more honest. Aspiration goes in a Future Vision section. |
| Data-loss posture | 24h RPO | **1h RPO** with WAL archiving | Grok's proposal is achievable and matches the product claim better. |
| Consent-token header | Not in API | **Placeholder `X-Consent-Token` in v1** | Zero cost, prevents API break when consent tokens arrive. |
| List + retrieve risk | Low / Low | **Medium / Medium** | Key names are sensitive. ChatGPT's "double duty" argument is conclusive. |
| Doc scope | Aspirational + MVP mixed | **MVP-first, with labeled Future Vision section** | ChatGPT's central challenge. |

---

## Proposed Doc Changes (to apply after review converges)

### New sections needed:
- §3.3: Subject-ID Migration (key rotation, version bumps)
- §4.6 addition: Key Examples (good and bad)
- §4.7 addition: 401 for auth failure
- §6.x: Volume Estimates & Data-Loss Posture
- §12 addition: Known Limitations (caller-relative namespaces, consent not enforced by service, revocation doesn't recall retrieved data)

### Sections to rewrite:
- §5 Human Consent Model — split into "declared" vs "enforced", add consent-token upgrade path
- §4.3 list — upgrade to medium risk
- §4.4 delete — may become admin-only
- §6.3 — explicit ingest canonicalization rule
- §6.8 Audit — add caller_id

### Open questions resolved:
- OQ-1: **Defer search.** Remove FTS5 from MVP schema and §6.4.
- OQ-3: **Moot** (depends on OQ-1, which is now deferred).

### Open questions — ALL RESOLVED after Round 3:
- ~~**OQ-1:** Delete agent-facing or human/admin-only?~~ **RESOLVED: human/admin-only**
- ~~**OQ-2:** Document count limit?~~ **RESOLVED: 10,000 docs/namespace**
- ~~**OQ-3:** Optional producer metadata?~~ **RESOLVED: Yes, max 2 KB, primitives only, labeled "caller-reported" everywhere**
- ~~**OQ-4:** Namespace freeze endpoint?~~ **RESOLVED: Yes, `POST /admin/namespace/{subject_id}/set-writable`**
- ~~**OQ-5:** Dashboard timing?~~ **RESOLVED: Day-1 minimal viable dashboard (list + retrieve + delete + revoke). ChatGPT pushed hard on this — if we claim human-facing controls, we must ship them day 1.**
- ~~**OQ-6:** Key naming — structural vs semantic?~~ **RESOLVED: Accept semantic keys, treat list as sensitive accordingly**

---

## Round 3: Final Convergence

### Grok: LOCKED
Provided a full replacement doc draft. Declared all questions resolved. Ready for implementation.

### ChatGPT: LOCKED with 3 refinements
Agreed on all locks but pushed on three final points:

**1. Dashboard must be day-1, not v0.1.**
> "If day 1 ships without a real human-facing view, then the thing is not meaningfully 'platform-governed with human-facing controls' yet."

Minimum day-1 dashboard: view keys, retrieve values, delete through human path, revoke future access.
**→ ACCEPT. The product claim requires it.**

**2. `metadata.producer` must be presented as "caller-reported" not trusted provenance.**
> "If the dashboard starts depending on it for explainability, users will infer trust from it even if the doc says it is untrusted."

UI must say "reported by caller" not imply system-verified identity.
**→ ACCEPT. Label it explicitly everywhere.**

**3. Migration needs an explicit state machine, not just freeze/migrate/switch.**
Proposed states: `normal` → `frozen-source` → `migrating` → `cutover-complete`
Critical rule: writes to the NEW namespace must ALSO be rejected until migration completes.
**→ ACCEPT. Prevents split-brain.**

### Also from ChatGPT:
- "Durable" needs qualification → use "beta-grade durable storage" or "durable within stated recovery objectives"
- Offered final red-team checklist pass before doc is frozen

---

## LOCKED DECISIONS from Rounds 1–3

These were locked before the Round 4 independence reframe. Status column shows which survive unchanged.

| # | Decision | Value | Survives reframe? |
|---|----------|-------|-------------------|
| 1 | First caller | AgentCafe proxy only (single-caller MVP) | **REOPENED** — service designed for multiple callers; AgentCafe is first deployment |
| 2 | Delete in agent API | **Removed** — human/admin-only | ✅ |
| 3 | Search in MVP | **Deferred** — exact-key + prefix list only | ✅ |
| 4 | List risk level | **Medium** — key names are sensitive | ✅ |
| 5 | Retrieve risk level | **Medium** | ✅ |
| 6 | RPO | **≤ 1 hour** (WAL to object storage every 5 min) | ✅ |
| 7 | RTO | **≤ 4 hours** (tested restore) | ✅ |
| 8 | Consent enforcement | **Platform-side only** in MVP; service trusts caller | **REOPENED** — if service has its own auth, it can enforce consent itself |
| 9 | X-Consent-Token header | **Placeholder in v1** (logged, not validated) | **REOPENED** — may become validated from day 1 if service owns auth |
| 10 | Document count limit | **10,000 per namespace** | ✅ |
| 11 | `metadata` field on store | **Optional, max 2 KB, primitives only, caller-reported** | ✅ |
| 12 | `total_count` in list | **Yes** | ✅ |
| 13 | Namespace freeze | **Yes** — `POST /admin/namespace/{subject_id}/set-writable` | ✅ |
| 14 | Migration state machine | `normal` → `frozen-source` → `migrating` → `cutover-complete` | ✅ (but migration trigger changes — human-owned namespace means service-side migration) |
| 15 | Dashboard timing | **Day-1 minimal** (list, retrieve, delete, revoke) | ✅ (strengthened — dashboard becomes primary product surface) |
| 16 | Product framing | "Platform-governed persistent state with human-facing controls" | **REOPENED** — may become "human-owned persistent state" for real this time |
| 17 | Durability language | "Beta-grade durable storage" / "durable within stated RPO" | ✅ |
| 18 | JSON canonicalization | Re-serialize on ingest, reject NaN/Inf | ✅ |
| 19 | `caller_id` in audit | **Yes** | ✅ |
| 20 | Key strategy | Semantic keys accepted; list treated as sensitive accordingly | ✅ |

**Summary: 16 of 20 decisions survive. 4 reopened by the independence question.**

---

## Round 4: Independence Reframe (Jeremy)

### Origin

After Rounds 1–3, Jeremy identified that the adversarial review had inadvertently re-coupled the service to AgentCafe. The "single-caller honesty" fix was correct in spirit but wrong in implementation — it made AgentCafe a design constraint instead of a deployment fact.

Jeremy's pressure test: "If we can't design Human Memory without any notion of AgentCafe, and then find AgentCafe to be incredibly useful on top, then AgentCafe doesn't really work."

### The Core Question

**Should Human Memory have its own account system so the human has a direct relationship with the service, independent of any platform?**

If yes:
- Human signs up for Human Memory directly
- Platforms (AgentCafe, others) request access via OAuth-style consent
- Service validates access tokens itself (no blind trust)
- `subject_id` derived from human's memory account, not platform's notion of the human
- Same human on two platforms = one namespace
- Dashboard is the primary product surface, not an afterthought

If no:
- Service remains a backend that platforms mediate
- "Human-owned" is aspirational language, not architectural reality
- Namespace portability is always a future promise

### What This Changes

| Aspect | Rounds 1–3 design | Independence proposal |
|--------|-------------------|----------------------|
| Namespace ownership | Platform owns namespace associated with human | Human owns namespace directly |
| Auth model | Service trusts caller blindly | Service validates access tokens |
| Consent enforcement | Platform-side only | Service-side from day 1 |
| Cross-platform | Same human = separate namespaces | Same human = one namespace |
| Dashboard role | Day-1 requirement | Core product surface |
| Platform value | Required dependency | Valuable convenience layer |

### What Doesn't Change

All technical internals survive: JSON handling, key validation, quotas, revision semantics, canonicalization, audit, durability posture, admin endpoints, metadata field, no delete, no search.

### Responses Received

#### Grok: Full YES

Entire team (Harper, Benjamin, Lucas, Grok) reviewed together. Verdict: go independent from day 1.

Proposed **lightweight independence model** (~2 weeks additional):
- Email + magic link accounts (no passwords)
- `memory_account_id` (UUID) replaces platform-derived `subject_id`
- OAuth-style redirect consent flow: platform redirects human to memory service, human approves, service issues scoped JWT
- `subject_id` removed from request bodies — inferred from token
- New endpoint: `POST /memory/consent`
- `X-Consent-Token` becomes a real validated JWT
- Consent enforcement moves to service layer
- Suggests "Relay" as a product nickname

#### ChatGPT: Conditional YES

Agrees the reframe is architecturally correct. Raises two important concerns:

**1. This is a category change, not a tweak.**
> "You are moving from a storage service behind a trusted proxy to an end-user product with developer platform characteristics."

Account lifecycle, token issuance/revocation, client registration, consent UX, dashboard UX, support burden, abuse handling, recovery flows, email infrastructure — these dominate the actual effort.

**2. Are you validating the right thing first?**
> "Do you want to validate the storage primitive first, or the ownership model first?"

If the goal is "does cross-session agent memory improve agent usefulness?" → platform-governed is simpler.
If the goal is "can we launch a user-owned memory service?" → independence is required.

**ChatGPT's alternative:** Staged approach.
- Phase 1: Build storage core as if it will become independent. Call it "AgentCafe Memory" honestly.
- Phase 2: Introduce human accounts + service-issued grants. Rename to "Human Memory" at that point.

**ChatGPT's auth recommendation:** "OAuth-shaped, not OAuth-complete."
- Service-owned accounts ✔
- Service-owned namespace identity ✔
- Service-validated tokens ✔
- Revocation by service ✔
- NOT needed day 1: self-service developer registration, standards-compliant OAuth, refresh tokens, public ecosystem

### Convergence

Both agree on:
- The reframe is architecturally correct
- The technical internals survive unchanged
- Full OAuth is overkill for MVP
- The auth should be "OAuth-shaped" — service issues scoped tokens, validates on every request
- 16 of 20 locked decisions survive

### Divergence

The only disagreement is **timing:**
- Grok: Do it now. ~2 weeks extra. Makes the product real.
- ChatGPT: Do it, but maybe stage it. Build the storage primitive first, prove agent memory matters, then add the ownership layer.

### The Decision (Jeremy's call)

**Option A — Independent from day 1 (Grok's position):**
Build magic-link accounts + scoped token auth + consent flow + dashboard as the MVP. ~2 weeks additional. The product name matches the architecture on launch day.

**Option B — Staged (ChatGPT's position):**
Build the storage core with the right internal architecture (ready for independence). Launch as platform-governed with honest naming. Add human accounts + rename in Phase 2.

**Option C — Hybrid:**
Build the storage core with human accounts and dashboard, but skip the OAuth redirect flow. AgentCafe gets a first-party integration key (simpler than OAuth) while the consent flow is built. Human can still sign up, see their data, delete, and revoke. Independence is real but the platform integration is simplified.

### Open Questions — Updated

- ~~**OQ-R4-1:** Strengthen or weaken?~~ **RESOLVED: Strengthens (unanimous)**
- ~~**OQ-R4-3:** Simplest auth model?~~ **RESOLVED: Magic-link + service-issued scoped JWTs (Grok), OAuth-shaped-not-complete (ChatGPT) — convergent**
- ~~**OQ-R4-4:** Platform-governed vs human-owned PMF?~~ **RESOLVED: Human-owned wins if you ship the ownership (Grok). Platform-governed is fine if you’re honest about it (ChatGPT).**
- **OQ-R4-2: STILL OPEN — Ship independence on day 1 or stage it?**

### The Bootstrap Problem (Jeremy, during review)

Ephemeral agents start knowing nothing. Human Memory is inert storage — it doesn't push, advertise, or brief. An agent won't look for memories unless something tells it to.

Three pieces of information an agent needs: **WHERE** (the service), **WHAT** (that memories exist and are relevant), **HOW** (auth/credentials). Even with all three, the agent doesn't know what specific keys to look for.

This creates a **storage vs activation** distinction:
- **Human Memory** = the vault. Standalone, human-owned, inert.
- **An orchestrator (e.g., AgentCafe)** = the briefing officer. Tells agents what’s in the vault, injects context, makes memory useful.

Neither is useful alone for ephemeral agents. But they're genuinely separate concerns. This may be the framing that resolves the independence question cleanly.

Open sub-questions:
- **OQ-R4-5:** Should the service provide a "briefing" endpoint (namespace summary, recent activity, relevant prefixes) so platforms can inject context efficiently?
- **OQ-R4-6:** Should there be a standard convention (root manifest key, `_index`) that agents always check first?
- **OQ-R4-7:** How does a future-variant agent discover work from a past-variant agent it never met?

### Agent Lifecycle Flow (Jeremy, continued walkthrough)

MCP + AgentCafe + Human Memory, three layers:

1. Agent wakes with MCP config → knows AgentCafe exists, knows "memory" is a capability
2. Agent goes to AgentCafe → "I'd like to access memory"
3. AgentCafe: "Who are you here for?"
4. **Two paths:**
   - **Sub-agent (low resistance):** Parent passed human identifier/token in spawn context. AgentCafe validates, grants scoped access. No human interaction.
   - **Top-level agent (high resistance):** No identifier. AgentCafe generates login link. Agent presents to human. Human authenticates via physical-world process. AgentCafe issues scoped token.
5. Agent has token → calls Human Memory
6. Agent calls `list` → discovers prior work, self-briefs

**Key principle:** Memories can't be accessed without a top-level agent getting permission from the human they represent.

**Product boundaries this implies:**
- **Human Memory** owns: storage, token validation, quotas, audit, dashboard
- **AgentCafe** owns: agent discovery, human auth ceremony, token issuance, sub-agent auth inheritance
- **MCP** is the protocol: how agents discover available tools

**Architectural implication:** Human Memory doesn't need its own account system — it needs to accept tokens from any authorized issuer. AgentCafe is the first issuer. Independence means the service doesn't care who issued the token, only that it's valid. This is different from both the "platform-governed" and "human-owned accounts" models discussed earlier.

---

## Round 5 — v2 Doc Review (ChatGPT + Grok)

Both reviewed the full `human-memory-service-design-v2.md`. Both agree v2 is the strongest version yet. Both flag remaining structural issues.

### ChatGPT: 5 Refinements

1. **MCP gets too much credit.** Discovery of existence ≠ operational judgment. Sharpen: "MCP provides capability discovery; naming conventions and agent behavior patterns provide practical retrieval."
2. **Cross-platform identity is the hardest unsolved problem.** Elevate it. Soften "all issuers must derive the same namespace_id" to a design requirement contingent on the identity anchor model, not a decree without a mechanism.
3. **Tension: "service never sees human identity" vs "service is the human-owned control surface."** Dashboard, revocation, account deletion all imply some user-facing account layer. If the service eventually has a lightweight direct human relationship, acknowledge that as a likely end-state.
4. **Risk 2 (broker compromise) slightly overstated.** One broker compromised = all namespaces that broker authorized are compromised. Don't let the mitigation sound stronger than it is.
5. **Add "What Human Memory is not responsible for" section near the top.** It does not decide relevance, inject memory into prompts, discover humans, orchestrate agents, or guarantee agents use memory well.

**Strategic judgment:** "The hardest unresolved issue is no longer 'what is the storage API?' It is 'what is the durable identity anchor that makes one human, one namespace true across issuers?'"

### Grok: 3 Structural Cracks

1. **MCP is underspecified.** What is it technically? Who injects the config into a brand-new agent? If the broker does it, discovery is still broker-gated. Proposes §2.1 with concrete definition.
   - **NOTE:** Grok incorrectly defined MCP as "Memory Control Protocol." MCP is Anthropic's **Model Context Protocol** — an existing open standard for agent-tool communication. The doc should reference it correctly while also noting that HM could publish MCP-compatible tool schemas.
2. **"No direct agent access" contradicts the vision.** §8.1 says agents must go through a broker. This means a standalone Python script or a Claude-native agent can't use HM without a broker. Proposes: agents CAN call HM directly with a valid token. Brokers are optional convenience layers. Humans can create Personal Access Tokens (PATs) from the dashboard.
3. **Phase 1 complexity budget.** Ship with single issuer + direct access. Keep multi-issuer tables in schema but gate behind feature flag.

Also proposes **Appendix D — Bootstrap Prompt** (copy-paste into any agent's system prompt).

### Convergence (Both agree)

- v2 is much stronger than v1
- MCP needs more precise claims
- Independence must be real, not aspirational
- The identity anchor is the hardest open problem
- The service likely needs some form of direct human relationship (PATs, lightweight accounts, or both)

### The Key Insight They're Converging On

Grok's "no direct agent access contradicts the vision" and ChatGPT's "dashboard implies a user-facing account layer" point to the same thing:

**The service needs both access paths:**
- **Broker path:** Platform authenticates human, issues scoped token, agent uses it. Seamless UX. (AgentCafe, future platforms.)
- **Direct path:** Human creates a PAT from the dashboard, gives it to any agent/script. No broker needed. True independence.

This means the service DOES need a lightweight direct human relationship — at minimum for the dashboard and PATs. This is closer to Grok's Round 4 "magic-link accounts" proposal than the Round 4 conclusion that "HM doesn't need its own account system."

### Updated Architectural Implication

The earlier conclusion ("HM doesn't need its own account system — it just validates tokens from any issuer") is **incomplete**. The service needs:
1. A lightweight account system (email + magic link) for the dashboard and PATs
2. Token validation for broker-issued tokens
3. Both paths produce valid scoped tokens — PATs are just self-issued

### Remaining Open Questions

- **OQ-R5-1:** Accept direct access + PATs as an access path alongside broker tokens?
- **OQ-R5-2:** Does the "What HM is not responsible for" section belong in §1 or as a new §?
- **OQ-R5-3:** How to correctly reference MCP (Model Context Protocol) — as a supported integration, not the sole discovery mechanism?
- **OQ-R5-4:** Soften the cross-platform identity requirement to a design aim, or keep it as a hard requirement with the mechanism TBD?

---

---

## Round 6 — UX Flow Exercise + API Gateway Pattern Discovery (March 9, 2026)

### Key Insight: AgentCafe Is an API Gateway

Jeremy identified that AgentCafe is architecturally an **API Gateway** (same pattern as Capital One's "Exchange layer"). This is a well-known pattern: clients call the gateway, the gateway validates auth and proxies to backend services. Services register with the gateway and trust its tokens.

**Implication for Human Memory:** HM is a backend service behind the gateway. For broker-mediated access, the flow is:

```
Agent → POST /cafe/order (service_id: "human-memory") → AgentCafe validates Passport → proxies to HM with trusted token + human identifier → HM executes
```

The agent never calls HM directly in the broker path. This is the full proxy model, same as every other AgentCafe service.

### Key Insight: Broker Auth ≠ OAuth Redirect

Previous rounds (Round 5) assumed HM would need an OAuth-style redirect for broker integration. Jeremy corrected this: AgentCafe's core value prop is verifying human intent behind AI actions. A company registering with AgentCafe is **intentionally outsourcing that verification**. HM should accept AgentCafe's token as pre-trusted, with the human identifier passed trivially in the request.

Two separate auth paths coexist:
- **AgentCafe proxy path:** Agent → AgentCafe → HM. Auth is AgentCafe's Passport. No HM account needed.
- **Direct path:** Agent → HM. Auth is a PAT issued by HM. HM account required.

### NEW DISCOVERY: Customer/Human Identity Mapping in Company Onboarding

When a company registers with AgentCafe, the onboarding wizard needs a step where the company defines **how to connect an AgentCafe user with a user in the company's own system.**

This is a general AgentCafe requirement, not HM-specific:
- **StayRight Hotels:** "We identify customers by email" or "by phone number" or "we don't have existing customer accounts"
- **Human Memory:** "We identify humans by verified email" → AgentCafe includes verified email in proxied request → HM derives namespace_id from it

This is the identity mapping problem, properly located: it's a **company onboarding concern**, not a per-request auth ceremony. The onboarding wizard collects the mapping rule once; AgentCafe applies it on every proxied request.

**Impact on AgentCafe onboarding wizard design:** Needs a new step in the flow (FLOW.md) for customer identity mapping configuration.

**Impact on HM design doc:** The cross-platform identity problem (§5.3) is partly solved by this — the mapping is defined at registration time, not at request time.

### Remaining Open Questions

- **Human write/edit from dashboard?** (control plane only, or also an editor?)
- **Can a namespace exist without an HM account?** (broker-created namespaces don't require one)
- **Who displays consent text?** The broker (per §7.4 requirements) or HM?
- **What identity claim format does AgentCafe pass?** Verified email is simplest for Phase 1.

---

### Jeremy Directive: This Is a Foundational Document, Not an MVP Spec

During Round 2, the group converged on "the doc should describe what we're building, not the aspiration." **Jeremy explicitly disagrees with this framing.**

This is a foundational design document. It must describe the **true vision** — human-owned accounts, service-enforced consent, cross-platform portability, the full architecture. The MVP is then carved *out of* that vision as a clearly labeled subset.

Building MVP-first and retrofitting the vision later is how we ended up with platform-coupled architecture that had to be torn out in Round 4.

**Impact on doc structure:**
- Vision sections describe the real system (not constrained to MVP)
- A clearly labeled section defines what ships first and what ships later
- Design decisions are made in service of the long-term architecture, not just the fastest path to launch
- "MVP" is a phasing decision, not an architectural boundary

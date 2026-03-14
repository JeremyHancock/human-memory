# Round 9 — Passport Contract Ownership Discussion

**Date:** March 11, 2026
**Participants:** Jeremy Hancock, Claude (Cascade)
**Context:** Immediately following the Round 9 D1 synthesis, all 6 questions resolved unanimously. This conversation addresses the next step — who owns the Passport Contract spec — and arrives at a significant architectural realization.

---

## Claude (Cascade):

Synthesis complete at `round9-d1-synthesis.md`. **D1 is fully resolved.** All 6 questions unanimous. Cascade-W accepted the hybrid with the consent-page language refinement — same landing spot as Grok and ChatGPT.

The Round 9 D1 file inventory:

| File | Contents |
|---|---|
| `round9-d1-revision.md` | Jeremy's proposal |
| `chatgpt-round9-d1.md` | ChatGPT response + Claude analysis |
| `grok-round9-d1.md` | Grok response + Claude analysis |
| `cascade-round9-d1.md` | Cascade-W response + Claude analysis |
| `grok-round9-d1-crossreview.md` | Grok reviewing ChatGPT + Cascade-W |
| `chatgpt-round9-d1-crossreview.md` | ChatGPT reviewing Grok + Cascade-W |
| `cascade-w-round9-d1-crossreview.md` | Cascade-W reviewing Grok + ChatGPT |
| `grok-round9-d1-q4-response.md` | Grok accepts Q4 tiebreaker |
| `chatgpt-round9-d1-q4-response.md` | ChatGPT accepts with trust-boundary condition |
| `cascade-w-round9-d1-q4-response.md` | Cascade-W accepts with consent-page condition |
| **`round9-d1-synthesis.md`** | **Final synthesis — all 6 resolved** |

Two paths forward:

1. **Passport Contract spec** — the per-request artifact schema, account-creation endpoint, revocation endpoint, and failure modes. This is what all three reviewers are calling for as the next artifact.
2. **D2/D4/D6 confirmation docs** — short documents confirming each is eliminated by the D1 contract.

Which do you want to tackle next?

---

## Jeremy:

Let's work out the Passport Contract spec. Let's talk first though. Who owns this spec? HM?

---

## Claude (Cascade):

It's a bilateral contract, but the ownership question matters because it determines who can change it unilaterally. Three ways to look at it:

**HM owns it (provider model):** HM publishes its API — endpoints, validation rules, response formats, error codes. AC conforms. This is the standard pattern: the resource server defines what it accepts. HM says "here's my account-creation endpoint, here's what I validate on each request, here's my revocation endpoint." Any gateway that wants to integrate with HM follows this spec.

**AC owns it (gateway model):** AC defines the passport format, the per-request artifact structure, and how consent flows work. HM must accept what AC presents. This follows from the Round 9 framing: "these are properties of AC that HM must design around."

**Joint ownership (interface contract):** Both sides co-own it. Neither can change it unilaterally. Changes require agreement.

The honest answer is that different pieces have different natural owners:

| Piece | Natural owner | Why |
|---|---|---|
| Per-request signed artifact format | **AC** | AC issues passports, AC signs artifacts |
| Linking token format | **HM** | HM issues it, HM validates it |
| API endpoints (account creation, revocation, request handling) | **HM** | HM's API surface |
| Validation rules | **HM** | HM decides what it accepts |
| Scope and prefix definitions | **Shared** | AC encodes them, HM enforces them |

The independence question is the real tension: if HM owns the spec, HM can serve multiple gateways (not just AC) by publishing a single API contract. If AC owns it, HM becomes AC-specific. Given that the design already contemplates multi-broker future-proofing, **HM owning the API spec** keeps HM independent — which is the whole point of the three-layer architecture.

AC owns the passport format. HM owns the API. The contract spec documents both, but HM is the publisher.

Does that framing feel right, or do you see it differently?

---

## Jeremy:

I think the tension is present because we're trying to do two design steps at the same time, in a sense. We are designing a service knowing that we're using AC as a Gateway, and more, THE Gateway for now. Yes, we're going to provide a human UX flow, but we're only talking about Agent access coming from AC and this is a service meant for Agent use. We are also trying to design HM to be a standalone service that could onboard to additional Gateways. I wonder if we should pick a lane. There's costs and benefits to making that decision and to not making it.

---

## Claude (Cascade):

You're right that we've been straddling this and it's creating drag on every decision. Let me lay out the three lanes honestly.

### Lane 1: AC-Specific

HM is built for AC. The spec says "AgentCafe" where it means "AgentCafe." One service credential, one signing key, one revocation endpoint. Every design question gets simpler because there's one integration partner.

- **Benefit:** Simpler spec, faster to ship, no premature abstraction. Every design decision has one answer instead of "well, if there were a second gateway..."
- **Cost:** If a second gateway ever comes, the auth layer gets redesigned. HM is coupled to AC's identity model. But that's a cost you pay later, only if it happens.

### Lane 2: Gateway-Agnostic

HM publishes a generic "Gateway Integration API." Any gateway that meets the spec can integrate. The spec says "gateway" not "AgentCafe." HM maintains a registry of trusted gateways, each with its own service credential.

- **Benefit:** HM is truly independent. Multi-gateway ready from day one. The three-layer architecture is real, not aspirational.
- **Cost:** You need gateway registration, per-gateway credential management, and the hard problem — identity reconciliation when two gateways present the same human. That last one is the expensive part. You're solving a problem that doesn't exist yet.

### Lane 3: Don't Decide (Current State)

Design for AC, but keep it "generic enough." Use abstract language like "gateway" in the spec but only implement for AC.

- **Benefit:** Feels flexible. Doesn't close doors.
- **Cost:** Every design question gets pulled in two directions. The Q4 debate was partly this — Cascade-W's multi-broker note, ChatGPT's "what if there's a second broker" argument. You end up with vague abstractions that serve neither goal well. This is the tension you're feeling right now.

### My honest take

**Lane 1 is the right pick, with one discipline:** don't hardcode AC's identity into the *protocol*. Use generic field names (`gateway_id`, `service_credential`) in the wire format, but the spec, the implementation, and the testing all assume AC is the only gateway. If a second gateway appears, you register it the same way — add a row to the trusted-gateways table, issue it a credential, done. The patterns (signed artifacts, linking tokens, revocation push) are the same for any gateway. You just don't *design for* or *test against* a second one until it exists.

The practical difference: Lane 1 means Q4's "what if two gateways present the same human?" question is **out of scope.** We don't solve it. We don't design for it. If it ever becomes real, we solve it then. That clears a lot of fog from the spec.

The risk of Lane 1 is that you build something that's subtly AC-shaped in ways that are hard to undo. The discipline of generic field names in the wire format is the guard against that — it forces the protocol to not depend on AC-specific concepts even though the implementation does.

Does that match your instinct, or are you leaning a different direction?

---

## Jeremy:

I agree that Lane 1 is the right pick. I'm also realizing that I might need to take what we've learned in this design so far and go back to AgentCafe. One of the main design intents at AC is a "ridiculously easy company onboarding". That means that we absolutely did not want to do custom onboardings like integrating with a strict provider model or negotiating an interface contract.

---

## Claude (Cascade):

That's a significant realization, and it reframes who owns the spec entirely.

If AC's design intent is "ridiculously easy company onboarding," then what we've been designing — a custom bilateral contract with linking tokens, account-creation endpoints, revocation webhooks, per-request signature formats — is the **opposite** of that. If every service on AC's menu required this level of negotiation, onboarding would be heavyweight.

This means the Passport Contract isn't an HM document. **It's an AC platform document.**

Think about it: every service on AC that has its own user accounts will face the same problems HM faces:
- **Account linking** — "this human on AC is the same human on my service"
- **Account creation** — "this human doesn't have an account on my service yet"
- **Authorization** — "what is this agent allowed to do on my service for this human?"
- **Revocation** — "this human revoked this agent's access"

Those are platform-level concerns. AC should solve them once, as a standard integration pattern. Services implement the standard. They don't negotiate a custom contract.

What that looks like:
- **AC defines the token format.** Services validate it using AC's public key. Services don't get a say in the claims structure — they implement what AC publishes.
- **AC defines the account-linking protocol.** Services expose a standard OAuth callback (or equivalent) that AC's consent flow redirects to. Not a custom "linking token" per service.
- **AC defines revocation delivery.** Webhook format, retry policy, payload shape. Services register a revocation endpoint during onboarding. Standard.
- **AC defines the per-request artifact format.** Services validate it the same way. Standard.

HM's job becomes: implement AC's standard integration pattern. Not: co-design a bilateral contract.

This has a big implication for what we do next. The Passport Contract spec might need to live on the AC side first — as AC's "Service Integration Standard" — with HM being the first service to implement it. The design work we've done in Round 9 is the **input** to that AC-side standard, not the final artifact itself.

Does this mean the next step is taking these learnings back to AC's design, rather than writing an HM-specific contract?

---

## Jeremy:

Yes, I think it does. I think it means that we've learned a lot from this design exercise and it's time to take all that we've learned back to inform/correct AC design. Let's pause our work here for now.

---

## Claude (Cascade):

Good stopping point. Here's the summary of what Round 9 accomplished:

### What We Resolved

- **All 6 D1 questions** — unanimous across 4 reviewers
- **D2, D4, D6** — eliminated by construction (no separate design needed)
- **Lane 1** — AC-specific design, no premature multi-gateway abstraction

### The Key Insight That Pauses Us

The Passport Contract (per-request artifacts, account linking, revocation) isn't an HM spec — it's an **AC platform spec**. AC's "ridiculously easy onboarding" intent means these are platform-level patterns that AC standardizes once, not bilateral contracts negotiated per service. HM is the first customer of that standard, not a co-author.

### What's Waiting When You Come Back

| Item | Status | Blocked on |
|---|---|---|
| Passport Contract spec | Paused | AC design work |
| D2/D4/D6 confirmation docs | Low priority | Nothing (just paperwork) |
| AC Service Integration Standard | Next | Takes Round 9 learnings as input |

All Round 9 files are in `round9-d1-synthesis.md` and the surrounding review docs. Memory is saved. Ready to pick back up whenever you are.

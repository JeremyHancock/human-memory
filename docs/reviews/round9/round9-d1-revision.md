# Human Memory — Round 9: Revised Proposal (D1 Impact)

**Date:** March 10, 2026
**From:** Jeremy (with Claude/Cascade)
**Context:** Read alongside `round8-synthesis.md`. This document describes a revised architectural framing that emerged from Jeremy's review of the Round 8 decisions. It focuses on the impact to D1 (Broker Assertion Contract) only. Impacts to D2, D4, and D6 will follow separately.

---

## The Problem with Round 8

Round 8 produced unanimous decisions, but several were built on "Phase 1 compromise" thinking — accepting known-wrong answers (email as identity anchor, zombie namespaces as defensible, HMAC derivation with key management debates) with the plan to fix them later. That's MVP reasoning applied during design. The end-goal architecture should be designed first; MVP sacrifices should be identified after.

More fundamentally: the four reviewers spent 8 rounds trying to secure a broker proxy path without fully grounding it in how AgentCafe actually works. This proposal corrects that.

---

## AgentCafe's Role — Two Non-Negotiable Properties

AgentCafe is two things:

1. **A gateway.** AC handles ALL communication between an agent and services. The agent never talks to HM directly. There is no point at which the agent contacts a service outside of AC.

2. **A consent authority.** AC verifies that a specific human has granted a specific agent the authority to act on their behalf in tightly defined ways at tightly defined endpoints. This authorization is encoded in the agent's passport.

These are not design options for HM to accept or reject. They are properties of AC that HM must design around.

---

## The Scenario

A human asks an agent to plan a trip. The agent does research, presents a plan, and the human says "not right now — we'll do it later." The agent wants to store this work somewhere durable so a future session can pick it up.

1. The agent goes to AgentCafe — a place it knows to find tools and services for agents.
2. It sees Human Memory on the menu. It doesn't have HM on its passport yet.
3. The agent asks its human: "I'd like to store a memory of this task at HM so we can work on it later. Can you approve this addition to my AC passport?"
4. The human opens their AC account and sees the pending request.
5. The consent page includes: scope (what the agent can do), prefix (where the agent can store), and a question: **"Do you have an account with Human Memory?"**
   - **If no:** Human approves. AC updates the passport. Done — HM will create an account for this human when AC first proxies a request.
   - **If yes:** Human is redirected to HM's login page. They authenticate with HM. HM issues a short-lived linking token back to AC — cryptographic proof of which HM account this human owns. AC stores the association. Human approves. AC updates the passport.
6. AC tells the agent: your passport now covers HM.
7. The agent sends a store request through AC.
8. AC proxies the request to HM, presenting the passport (which now includes HM authorization, and, if applicable, the linking token for first-time account association).
9. HM processes the request.

---

## What This Changes About D1

### Round 8's D1 (Model B)

Round 8 framed D1 as: "When AgentCafe proxies a request to HM, what does HM receive?"

The answer was Model B — two artifacts:
- A **service credential** proving "I am AgentCafe" (X-Service-Key header or mTLS)
- A **human assertion** — a short-lived JWT carrying human identity, scopes, consent reference, audience, expiry

HM validates both independently. This separates "which broker is calling" from "which human and which rights."

### What stays the same

The mechanism is largely the same. AC still authenticates itself to HM (service credential). AC still presents human authorization information (the passport claims). HM still validates both.

### What changes

**1. The framing shifts from "broker assertion" to "passport presentation."**

Round 8 treated the token as something AC constructs per-request to assert facts about a human. The revised framing: the passport is the agent's credential, issued during the consent flow, encoding exactly what the human authorized. AC presents it to HM on the agent's behalf because AC is the gateway — not because AC is making claims of its own.

This is not just naming. It changes what the token represents:
- Round 8: "AC asserts that this human consented to X" (AC is the asserter, HM must trust AC's assertion)
- Revised: "This human authorized this agent for X, as verified by AC during consent" (the human is the authority, AC is the verifier, the passport is the proof)

**2. The human assertion JWT may carry a linking token on first use.**

For humans who already have an HM account, the first proxied request includes a one-time linking token issued by HM during the consent flow. This token is cryptographic proof of HM account ownership — not an email claim, not a self-reported identifier.

AC stores the association on its side. In both paths — linking (existing HM user signs in) and account creation (new user, HM creates account via API) — HM returns an account identifier to AC. AC stores this identifier as part of the passport alongside the approved HM scopes and prefixes. On subsequent requests, AC includes the account identifier. HM doesn't need to know it's talking to a proxy — it just processes requests for an account.

The passport's HM section looks something like:
- **HM account ID:** `hm_abc123`
- **Scopes:** `[memory:store, memory:retrieve]`
- **Prefixes:** `["travel/"]`

**3. Account creation is part of the contract.**

For new humans (no HM account), HM creates an account when AC first proxies a request. This is not a side effect or a "zombie namespace" — it's an explicit part of the AC-to-HM contract. HM sends a welcome email — not because it knows a proxy created the account, but because the account was created without sign-in credentials. The distinction is credential-less signup vs. full signup, not proxy vs. direct.

This means the contract must define: what identity information does AC provide for new-human account creation? At minimum: AC's verified identity for the human (e.g., email) and the consent scope. HM uses this to create the account and send the welcome email.

**4. "Phase 1 pragmatism" is removed.**

Round 8's D1 accepted Model B "with Phase 1 pragmatism" — deferring per-request signatures to Phase 1.5, accepting 30-second TTL as "good enough" replay protection. The revised approach: design the full contract first. If per-request signatures are the right end-goal, specify them. Then identify what can be deferred for the first release as a clearly documented cut, not a design decision.

---

## Questions for Reviewers

Given this revised framing, and focusing on D1 only:

1. **Does the passport-presentation framing change anything about the validation steps HM must perform?** Or is it just a conceptual rename of the same mechanism?

2. **The linking token adds a new artifact to the first request for existing HM users.** What should this token look like? Who issues it (HM, during the OAuth-style redirect)? What claims does it carry? How does HM validate it on receipt?

3. **Is an account identifier sufficient for subsequent requests, or does HM also need to issue AC a token?** The proposal is that HM returns an account identifier (during linking or account creation), AC stores it in the passport, and AC includes it on every request. But should AC also hold an HM-issued token (like a long-lived service token or a PAT-equivalent) for ongoing authentication? Or is the combination of AC's service credential + the account identifier enough for HM to process the request?

4. **For new-human account creation:** What minimum identity information must AC provide? Is AC's verified email sufficient, or does HM need more? What are the risks of HM trusting AC's identity claim for account creation?

5. **Per-request signatures:** Round 8 deferred these. If we're designing the end-goal contract, should the passport (or a per-request wrapper around it) include a signature covering the specific operation + key + timestamp? What's the actual security benefit over short-lived JWTs with jti?

6. **Revocation:** If the human revokes consent on AC, the passport becomes invalid. How does HM learn about this? Options: (a) passport TTL is short enough that expiry handles it, (b) AC pushes revocation events to HM, (c) HM checks a revocation endpoint on AC. Which is the right end-goal design?

---

**This document covers D1 only. Impacts to D2 (namespace derivation — likely eliminated), D4 (zombie namespaces — solved at consent time), and D6 (identity anchor — HM internal UUID) will follow in separate focused documents.**

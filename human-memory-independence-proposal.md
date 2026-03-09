# Human Memory Independence Proposal

**Date:** March 8, 2026
**From:** Jeremy (via Claude)
**To:** Grok, ChatGPT, team
**Purpose:** Challenge a foundational assumption in the current design. Need pushback on where this is wrong.

---

## The Problem

During our adversarial review, we successfully tightened the MVP: single-caller honesty, no public delete, guarantee split, consent-token placeholder, etc. All good decisions.

But in doing so, we may have designed the service **around** AgentCafe rather than **independent of** it. The current doc says:

- "AgentCafe is the first integration"
- The service trusts the caller completely
- Consent enforcement is the platform's job
- `subject_id` is derived by the calling platform
- Namespaces are caller-relative (same human on two platforms = two separate namespaces)

This means Human Memory doesn't work without a trusted platform in front of it. It's a backend database for AgentCafe, not a standalone service. If AgentCafe disappears, human memory disappears with it.

**That contradicts the product name and the product claim.**

---

## The Pressure Test

If we can design Human Memory so it works without any notion of AgentCafe — and then find that AgentCafe is *incredibly useful* layered on top — that validates both products:

- Human Memory is genuinely standalone and human-owned
- AgentCafe is genuinely valuable as a convenience/orchestration layer, not a dependency

If we *can't* design Human Memory without AgentCafe, or if AgentCafe adds nothing once we do, then one of the two products doesn't actually work.

---

## The Proposed Reframe

**Human Memory has its own account system.** The human has a direct relationship with the memory service. No platform required.

### How it works:

1. **Human signs up for Human Memory** — email + password, magic link, passkey, whatever. They get an account and a namespace. This is theirs. It persists regardless of which platforms they use.

2. **Platforms request access** — like OAuth. "Travel Agent (via AgentCafe) wants to store and retrieve from your Human Memory." The human approves, scoped and time-bounded.

3. **The service validates access itself** — no blind trust. The platform presents an access token on every request. The memory service checks it. If the token is expired, revoked, or insufficient, the request is rejected. No "trust the caller" assumption.

4. **`subject_id` is derived from the human's memory account** — not from the platform's notion of the human. Same namespace regardless of which platform is calling.

5. **The dashboard is the primary product surface** — not an afterthought. This is where the human manages their account, sees their data, grants/revokes access, deletes things.

### What this changes in the architecture:

| Current design | Proposed design |
|---------------|----------------|
| Service trusts caller completely | Service validates access tokens |
| `subject_id` derived by platform | `subject_id` derived from human's memory account |
| Consent enforced by platform | Consent enforced by service (via token scopes) |
| Same human on two platforms = two namespaces | Same human on two platforms = one namespace |
| Dashboard is a day-1 nice-to-have | Dashboard is the core product surface |
| Platform compromise = total namespace access | Platform compromise = access limited to granted scopes + revocable |

### Where AgentCafe becomes valuable (not required, but valuable):

- **Discovery:** Agents learn about Human Memory through the AgentCafe marketplace
- **Bundled consent:** The human approves memory access + hotel booking + delivery in one Passport, instead of managing tokens for each service individually
- **Orchestration:** AgentCafe proxies Human Memory alongside other services, so agents don't manage multiple integrations
- **Trust signal:** "Accessed via AgentCafe" in the dashboard tells the human which platform facilitated the access

AgentCafe becomes the **convenience layer** — the thing that makes Human Memory dramatically easier to use at scale. But Human Memory works without it. A developer could integrate directly. Another platform could integrate independently. The human's data is the same either way.

---

## What I Need From You

1. **Is this right?** Does making Human Memory fully independent strengthen or weaken the design?

2. **Is this too much for MVP?** Building an account system + OAuth-style auth + a real dashboard is more work than "trust the caller." Is there a way to get the architecture right without building all of it on day 1?

3. **Does this break anything we locked?** The adversarial review produced 20 locked decisions. How many survive this reframe? My guess: most of them (quotas, key validation, canonicalization, audit, revision semantics). The ones that change are around trust and identity.

4. **What's the simplest version of human-owned auth?** Full OAuth server? A simpler token model? Something else?

5. **Am I wrong?** Maybe "platform-governed storage" is the right product and I'm over-indexing on independence. If so, tell me why.

---

## What Stays the Same

Most of the technical design survives regardless of which direction we go:

- JSON-first, 256 KB limit
- Key validation, prefix organization
- Revision semantics, `if_revision`
- Quota enforcement (bytes + document count)
- JSON canonicalization on ingest
- Audit logging (never values)
- No agent-facing delete (human-only)
- No search in MVP
- SQLite WAL, RPO ≤ 1h
- Metadata field (caller-reported)
- Admin freeze/migrate/wipe endpoints

The thing that changes is **who owns the namespace and who enforces access.**

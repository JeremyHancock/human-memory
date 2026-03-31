# HM Response to AC Phase 2 Feedback

**Date:** 2026-03-26
**From:** Human Memory team
**Re:** Reply to `phase-2-hm-feedback-response.md`

Thank you for the thorough response and fast turnaround on the documentation improvements. The configuration template and onboarding guide are exactly what we needed during integration — having those from day one would have saved the blocking Q&A round entirely. Future integrators will benefit.

We're writing back because item #4 (brokered account model) deserves discussion before we implement. We agree with the core recommendation but want to flag two issues — one practical, one architectural — that affect how we build it and that may be relevant for your onboarding guidance to future services.

---

## We agree: synthetic emails should go

Your critique is correct on every point. The `ac_{hash}@ac.internal` pattern was a schema workaround that we knew was wrong at the time. It conflates identity spaces, creates phantom records, and won't generalize. We'll implement nullable email + account_type as recommended.

---

## Issue 1: SQLite migration complexity

Your suggested migration — `ALTER TABLE accounts ALTER COLUMN email DROP NOT NULL` — is PostgreSQL syntax. HM runs SQLite in production.

SQLite does not support `ALTER COLUMN`. Making a NOT NULL column nullable requires a full table recreation:

1. Create new table with the updated schema (email nullable, account_type column)
2. Copy all existing rows
3. Drop the original table
4. Rename the new table
5. Recreate all indexes and foreign key references

This is the riskiest migration pattern in SQLite — a bug in the copy step means data loss. It's absolutely doable (we have WAL backup, migration rollback, and checkpoint-on-shutdown), but it's not the "relatively small schema change" the response suggested.

**Why this matters for AC's onboarding guidance:** You'll onboard services running Postgres, MySQL, SQLite, maybe others. The recommendation to "make email nullable" is schema-engine-dependent in its difficulty. Future onboarding docs should note that for SQLite-based services, this class of migration (altering column constraints) requires table recreation, and services should plan accordingly.

---

## Issue 2: Scope isolation and namespace fragmentation

Recommendation #4 states:

> Brokered accounts should not be eligible for PAT issuance or direct login. They exist only in the AC-brokered auth path.

We agree brokered accounts shouldn't support direct login (there's no email to send a magic link to). But blocking PAT issuance creates a real problem.

### The scenario

1. A human signs up directly at memory.agentcafe.io. They get account `hm_abc` with namespace `ns_123`. They create PATs, store memories.
2. Later, the same human connects through AC. AC sends `account-create` with an opaque ID hash. HM creates a *second* account `hm_def` with namespace `ns_456`.
3. The human's memories are now split across two namespaces.

Because AC chose `opaque_id` mode for HM, we never learn the human's real email — we can't match the brokered account to the direct one. If we also block PAT issuance on brokered accounts, the two namespaces are permanently siloed with no bridge.

### Our position

We'll implement the login restriction (no magic link for brokered accounts) immediately. For PAT issuance, we'd prefer to treat it as a **policy check in the route handler** rather than a schema-level constraint. This lets us relax it later when account linking exists (Phase 3 on our roadmap) without another migration.

Concretely: the PAT creation route will reject requests from brokered accounts today, but via an `if account_type == 'ac_brokered': return 403` guard — not via a database constraint that's harder to evolve.

### The deeper question for AC

This fragmentation problem isn't HM-specific. Any service that has both direct signup and AC-brokered access will face it. The human is one person with two accounts and no way to link them, because `opaque_id` mode deliberately hides the correlator (email) that would enable matching.

How is AC thinking about this? Some options we see:

- **AC-initiated account linking.** AC knows both the human's email and their opaque hash. AC could offer a "link existing account" flow that tells the service "these two accounts are the same human" — without revealing the email to the service.
- **Service-initiated claim.** The human logs into the service directly and initiates a "connect my AC account" flow, where AC confirms the match.
- **Namespace portability.** Instead of linking accounts, allow namespace transfer so the human can consolidate.

We don't need this solved now, but it would help to know if AC has a position, since it affects whether we invest in making brokered accounts more or less isolated.

---

## What we're building

Pending this discussion, our implementation plan is:

1. Schema v4 migration: nullable email, `account_type` column (table recreation for SQLite)
2. `account-create` sets `account_type = 'ac_brokered'`, email = NULL
3. Direct signup continues as-is (`account_type = 'direct'`, email required)
4. PAT creation blocked for brokered accounts via route-level policy (not schema constraint)
5. Admin/dashboard display uses "AC-brokered (hash prefix)" label instead of synthetic email
6. Remove synthetic email generation from integration router

We can proceed on 1-3 and 5-6 regardless of the scope isolation discussion. Item 4 is where we want alignment.

---

## On the positive notes

Glad the dual auth middleware and test patterns landed well. The `_inject_key()` / `_clear()` pattern for JWKS testing was born out of necessity — happy to see it formalized in the SDK. If it helps, we can share our full test fixture setup (`conftest.py`) as a reference implementation for the SDK docs.

One request: when the SDK test helpers ship, could you include a `make_test_artifact()` helper that generates valid artifacts for a given action/scope/hash? We built one internally for our test suite and it would have saved a full day of integration work if it had existed in the SDK from the start.

# Phase 2 Integration Notes — HM as First Jointly-Verified Service

**Purpose:** Running log of pain points, friction, and positive experiences during HM's integration with AgentCafe's Service Integration Standard. Intended as feedback for the AC team.

**Started:** 2026-03-25

---

## Spec Reading Experience

### Positives
- **Three-doc structure is good.** Artifact 0 (proxy behavior), Artifact 1 (per-request artifact), and Artifact 2 (service contract) have clear ownership boundaries. Never had to guess which doc was authoritative.
- **MVS sections are invaluable.** Every spec has a "Minimum Viable Slice for HM" section that explicitly scopes what HM needs vs. what's deferred. This saved significant planning time — we didn't have to derive the MVS ourselves.
- **Stripe thought experiments.** Each spec validates against a second hypothetical service (Stripe). This made it easy to distinguish HM-specific simplifications from protocol requirements.
- **Explicit MUST/SHOULD/MAY.** The validation rules table in Artifact 1 §6.1 is exactly what an implementer needs — no ambiguity about what's required.

### Friction
- **Cross-referencing between specs.** The `sub` claim is defined in Artifact 1, populated in Artifact 0 (Gate 3/4), and its source (`service_account_id`) is created via Artifact 2's account-create flow. Understanding the full lifecycle required reading all three docs. A "data flow diagram" showing how a claim value originates and flows through the system would help future integrators.
- **Example paths inconsistent.** Artifact 1 §5.2 example uses `/api/v1/memory/store` but HM's actual routes have no version prefix. We flagged this in Q&A and AC confirmed no prefix — but an integrator reading the spec in isolation might assume the `/api/v1/` prefix is required. Suggest: use a generic placeholder like `/service/endpoint` in examples, or note explicitly that paths are service-defined.
- **`identity_matching: opaque_id` implications not fully spelled out.** Artifact 2 §7.3 says "opaque_id only" for HM, and §A.2 says the `identity_claim` field is "omitted from the request entirely" for opaque_id. But the account-check/create request examples all show `identity_claim` with email. An integrator implementing opaque_id mode has to mentally diff the examples. Suggest: add an opaque_id variant of the request examples.
- **`consent_ref` is both policy_id and card_id.** This is documented but takes a moment to internalize — the same field serves two purposes. Revocation works identically for both, which is elegant, but the naming is a bit confusing on first read.

### Questions We Had to Ask
See `docs/phase-2-questions-for-ac.md` — 6 questions total, 3 blocking. The blocking ones were all "what values do we agree on" (action IDs, paths, credentials) rather than spec ambiguities. This suggests the specs are architecturally sound but need a "configuration agreement" appendix for each new service integration.

---

## Implementation Notes

### Step 1: Config + Schema Migration
- **Smooth.** Adding `AC_SERVICE_KEY`, `AC_JWKS_URL`, `AC_JWKS_CACHE_TTL_SECONDS` to pydantic-settings was trivial. The migration system (schema v1→v2) worked exactly as designed — two new tables (`ac_namespace_bindings`, `revoked_consent_refs`), idempotent, transactional.
- **Observation:** The `ac_namespace_bindings` table has no foreign key on `namespace_id` because AC-brokered accounts and HM accounts are created in the same transaction but across different services. This was the right call — no constraint violations.

### Step 2: JWKS Fetcher Service
- **Straightforward build.** The spec's caching requirements (§7.2, §7.3) are precise: cache TTL 300s, cooldown 60s on unknown kid, never poll. Implementation is a singleton with `threading.Lock`, same pattern as HM's existing rate limiter.
- **Positive:** The `kid` prefix convention (`art_` for artifact keys) makes it easy to filter in tests and debugging. Even though `kid` matching is authoritative, the prefix is a nice human-readable signal.
- **Testing note:** The `_inject_key()` test helper was essential — JWKS HTTP fetch isn't needed in unit tests. Services will need this pattern; consider providing it in the SDK.

### Step 3: JTI Replay Guard
- **Simple, clean build.** In-memory dict with 60s TTL, lazy prune every 100 calls. 7 tests including thread safety (10 threads racing on same jti — exactly one wins).
- **Observation:** The spec says MUST for mutating actions, SHOULD for reads. We implemented tracking for all actions (negligible cost, better defense-in-depth). The distinction only matters conceptually.

### Step 4: Service Credential Auth + Integration Endpoints
- **Account creation friction.** HM's `create_account()` requires email. AC's opaque_id mode has no email. Solution: synthetic email `ac_{hash[:16]}@ac.internal`. This works but is a mild smell — a service that doesn't use email at all would need a similar workaround. **Suggestion:** The Service Contract should note that services may need to create accounts without human-facing identity. The synthetic email pattern should be documented somewhere.
- **Idempotent account-create.** The spec says idempotent on `ac_human_id_hash`. Straightforward — check binding first, create only if absent. 13 integration tests cover all paths.

### Step 5: Artifact Validation Service
- **The core security implementation.** 11 distinct validation checks per the MUST table in §6.1. Each check has its own error code from §8. 19 unit tests — one per check plus edge cases.
- **Positive: The spec's validation table is implementer-friendly.** Translating it to code was nearly mechanical. Each row → one check → one error → one test. This is exactly the right level of specification.
- **`request_hash` implementation was clean.** `SHA-256(METHOD\n + normalized_path\n + body_bytes)` — the spec's choice to use raw bytes (not RFC 8785 canonicalization) was the right call. Zero ambiguity in implementation.
- **Timing-safe comparisons.** Used `hmac.compare_digest` for request_hash comparison (defense against timing side-channels). The spec doesn't mandate this but it's cheap insurance.
- **Error format compliance.** Every error includes `error`, `message`, and `jti` (when parseable) per §8. This will make debugging easier across the AC/HM boundary.

### Step 6: Dual Auth Middleware
- **The most architecturally sensitive change.** Modified `get_current_token_claims()` to route between PAT and artifact auth based on `X-AgentCafe-Authorization` header presence.
- **Critical detail: `request.body()` caching.** Starlette caches the body in `self._body` after first read. The auth dependency reads raw bytes for request_hash validation; Pydantic later reads the cached version for endpoint parsing. This works correctly — verified in integration tests (store, retrieve, list, search, briefing all pass via artifact auth).
- **Scope mapping.** AC scopes (`human-memory:store`) → HM scopes (`memory:store`). Simple dict lookup. `human-memory:briefing` → `memory:list` (briefing uses list scope).
- **PAT regression: zero impact.** All 234 existing PAT-path tests pass unchanged. The `X-AgentCafe-Authorization` header detection cleanly separates the two paths.
- **11 integration tests** cover end-to-end artifact auth through every memory endpoint, namespace isolation between AC and PAT users, and error cases.

### Overall Experience

**What worked well:**
- The spec's MUST/SHOULD/MAY tables were directly translatable to code and tests.
- The MVS sections prevented scope creep — we knew exactly what to build.
- The error code table (§8) meant we never had to invent error responses.
- The Q&A process (6 questions, 3 blocking) resolved all ambiguities in one round.

**What could be improved for future integrators:**
1. **Configuration agreement template.** The blocking questions were all "what values do we agree on?" A standard template (action IDs, paths, scopes, credential exchange method) would reduce the Q&A round to one document.
2. **Data flow diagram.** How `ac_human_id_hash` flows from account-create through binding storage to artifact validation is spread across three specs. A single "lifecycle of an identity binding" diagram would help.
3. **Opaque_id example requests.** The examples all show email-based flows. An opaque_id mode walkthrough would save implementers time.
4. **Synthetic account guidance.** Services that don't natively use email need to handle account creation without real identity. Document the synthetic email/ID pattern or provide a "headless account" concept in the contract.
5. **SDK test helpers spec.** The `_inject_key()` and `_clear()` patterns on JWKS fetcher and replay guard are essential for testing. If the SDK includes these, document them prominently.

**Test count:** 65 new tests (7 schema, 8 JWKS, 7 replay guard, 19 artifact validation, 13 integration endpoints, 11 AC auth integration). Total: 299 tests.

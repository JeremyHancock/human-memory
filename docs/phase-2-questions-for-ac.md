# Phase 2 Questions for AgentCafe Team

**Date:** 2026-03-25
**From:** Human Memory team
**Re:** Service Integration Standard — HM as first jointly-verified service

We've reviewed all three specs (Artifacts 0, 1, 2). The HM MVS scoping is clear and we can see what to build. Before starting implementation, we need answers to the following.

Questions are ordered by priority. The first three are blocking — we can't write validation or integration endpoint code without them.

---

## Blocking

### Q1: Action registry — IDs, paths, and which operations are jointly-verified

AC's `proxy_configs` table has one row per action. Each row defines `action_id`, `backend_path`, `backend_method`, and `integration_mode`. We need the values you'll configure for HM.

HM has five agent-facing operations. Here are their current routes:

| Operation | Method | Path |
|-----------|--------|------|
| Store | POST | `/memory/store` |
| Retrieve | POST | `/memory/retrieve` |
| List | POST | `/memory/list` |
| Search | POST | `/memory/search` |
| Briefing | POST | `/memory/briefing` |

**(a)** Which of these become `jointly_verified`? All five, or a subset?

**(b)** What `action_id` will you assign to each? This value appears in the artifact's `action` claim (MUST-check, Artifact 1 §6.1) and in the `scopes` array as `human-memory:<action_id>`. For reference, HM's existing PAT scopes are `memory:store`, `memory:retrieve`, `memory:list`, `memory:search`.

**(c)** What `backend_path` will you configure for each? The artifact's `request_hash` binds `METHOD + "\n" + normalized_path + "\n" + body_bytes` (Artifact 1 §3.1). Both AC and HM must use the exact same path string. Note: HM's routes have no version prefix — they're at root level (e.g., `/memory/store`, not `/api/v1/memory/store`). The spec's examples use `/api/v1/memory/store` in some places, which would cause `request_hash_mismatch` if that's what AC configures.

### Q2: Credential exchange

The spec defines two separate credentials AC uses to talk to HM:

1. **`backend_auth_header`** — sent in the `Authorization` header on every proxied request (alongside the artifact in `X-AgentCafe-Authorization`). Stored per-action in `proxy_configs`.
2. **`integration_auth_header`** — sent in the `Authorization` header on `/integration/*` endpoint calls (account-check, account-create, revoke). Stored per-service in `service_integration_configs` (or hard-coded for MVS).

**(a)** How should these be provisioned? Options we see:
- HM generates static API keys and shares them out-of-band
- AC generates them and tells HM what to expect
- Some other mechanism

**(b)** Should they be the same credential or different? (Artifact 2 §2.2 says they "may be the same value... but stored independently.")

**(c)** What format? A static Bearer token string, or something else? HM currently validates RS256 JWTs as PATs — we'd rather not conflate PAT validation with service-credential validation, so a simple opaque Bearer token checked via timing-safe comparison seems cleaner. Does that work for AC?

### Q3: `service_id` confirmation

The MVS config (Artifact 0 §12.3) uses `"human-memory"`. HM will hard-code this as the expected `aud` claim value in artifact validation. Please confirm this is the canonical `service_id` that AC will use in `proxy_configs`, in artifact `aud` claims, and in `scopes` arrays.

---

## Important — non-blocking but needed before integration testing

### Q4: JWKS endpoint status

HM must fetch AC's public keys to verify artifact signatures (Artifact 1 §7).

**(a)** What is the URL? The spec references `https://agentcafe.io/.well-known/jwks.json`. Is this endpoint live, or planned?

**(b)** Is there a staging/dev endpoint? For local development, HM could mock the JWKS response, but a real endpoint simplifies integration testing.

**(c)** Will artifact keys use the `art_` kid prefix described in Artifact 1 §7.1? HM will filter JWKS entries by `kid` matching (not prefix), but knowing the convention helps with logging and debugging.

### Q5: Auth path coexistence

HM currently serves agents directly via PATs (Phase 1). Phase 2 adds AC-brokered access via artifacts. We plan to support both simultaneously:

- If `X-AgentCafe-Authorization` header is present → artifact validation path (verify JWT against AC's JWKS, enforce all MUST checks from Artifact 1 §6.1, resolve namespace from artifact's `sub` claim)
- If absent → existing PAT validation path (verify JWT against HM's own keys, resolve namespace from PAT claims)

Is this the intended model? Or does AC expect all agent access to eventually route through the broker? This affects whether we treat PATs as a permanent first-class path or a transitional one.

### Q6: Timeline and sequencing

**(a)** Is AC building its side (ArtifactKeyManager, JWKS endpoint, Gate 3/4 in router.py, consent flow extensions) in parallel with HM's work? Or should HM implement first?

**(b)** For HM development: should we mock AC's artifact signing locally (generate our own test artifact keys), or will AC provide test keys / a dev JWKS endpoint?

---

## Not questions — things we've confirmed from reading the specs

For your awareness, here's what we're clear on. No response needed unless something below is wrong.

- **`service_account_id` is HM's choice.** We'll return HM's namespace ID (`ns_` prefixed) from account-create. This becomes the artifact `sub` claim. AC treats it as opaque.
- **Identity matching is `opaque_id`.** AC sends only `ac_human_id_hash` (no email) in account-check/create. HM creates namespaces keyed on this hash. Existing email-based HM accounts (from Phase 1 PATs) won't be matched — AC-brokered users get separate namespaces. This is acceptable for MVS.
- **HM MVS integration endpoints.** We'll implement the three specified in Artifact 2 §7.1: `POST /integration/account-check`, `POST /integration/account-create`, `POST /integration/revoke`. Using default paths.
- **`jti` replay detection.** MUST for `memory:store` (mutating). SHOULD for retrieve/list/search/briefing (read-only). 60-second tracking window.
- **Revocation model.** HM stores revoked `consent_ref` values and rejects any artifact whose `consent_ref` matches a revoked value. Revocation delivery is synchronous for MVS (HM is co-located).
- **Error response format.** HM will return the error codes from Artifact 1 §8 (`artifact_missing`, `artifact_invalid`, `artifact_expired`, `request_hash_mismatch`, etc.) so AC's router can translate them per Artifact 0 §6.4.

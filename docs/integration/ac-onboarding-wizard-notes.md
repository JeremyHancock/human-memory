# AC Onboarding Wizard Notes — HM as First Service

**Purpose:** Feedback on the AgentCafe service onboarding wizard experience. Intended for the AC team.

**Date:** 2026-04-07
**Service:** Human Memory (`human-memory`)
**Outcome:** Published successfully. 7 actions, 7-day quarantine active.

---

## Overall Flow

Four-step wizard: Spec Input → Review → Policy → Preview & Publish.

**The good:** The flow is logical and low-friction. Uploading an OpenAPI spec and getting a parsed Menu entry in minutes is a strong experience. The preview step showing the exact JSON agents will see is excellent — it let us catch mistakes before publishing.

**The rough edges:** The wizard makes reasonable assumptions that don't hold for every API design pattern. Most of our corrections were fighting defaults that assumed POST = write and operationId = action name. Details below.

---

## Step 1: Spec Input

### What We Did

Pointed the wizard at our FastAPI auto-generated spec: `https://memory.agentcafe.io/openapi.json`

### Problem: Full spec includes non-agent endpoints

FastAPI generates an OpenAPI spec for *all* routes — dashboard, admin, auth, integration, landing page, and the actual agent-facing memory endpoints. The wizard parsed everything and created action policies for internal endpoints that should never be exposed to agents.

**What we had to do:** Create a curated agent-only spec (`docs/openapi-agentcafe.json`) with only the 7 agent-facing endpoints and re-upload.

**Suggestion:** Either:
- Let the service owner select/deselect endpoints after parsing ("Include in Menu?" checkbox per endpoint)
- Support OpenAPI tags as a filter (e.g., "only include endpoints tagged `memory`")
- Document in onboarding guide: "If your framework auto-generates OpenAPI, consider providing a curated spec with only agent-facing endpoints"

### Problem: operationId becomes the action name

FastAPI generates operationIds like `store_memory_store_post` (function_name + path + method). The wizard used these verbatim, producing action names like `storememorystorepost` and scopes like `human-memory:storememorystorepo` (truncated).

**What we had to do:** Set clean `operationId` values in the curated spec (e.g., `store`, `retrieve`, `listKeys`).

**Suggestion:** The wizard could:
- Show a warning when operationIds look auto-generated (heuristic: contains path segments or HTTP methods)
- Offer to derive action names from the path instead (e.g., `/memory/store` → `store`)
- Let the service owner edit action names inline during the Review step

---

## Step 2: Review

No issues. The parsed schema and endpoint list were accurate given the input spec. This step worked well.

---

## Step 3: Policy

### Problem: POST = WRITE assumption

The wizard classified all POST endpoints as WRITE / MEDIUM RISK / Tier-2 consent. For HM, 5 of 7 endpoints use POST but are semantically read-only — they use POST because they accept a JSON request body (e.g., sending a key to retrieve a document).

This is a common API pattern (GraphQL uses POST for all queries, Elasticsearch uses POST for search, etc.). The wizard has no way to know the semantic intent from the HTTP method alone.

**What we had to do:** We added `x-ac-read-only: true` to the curated spec, but the wizard didn't pick it up. The READ/WRITE classifications appear to be fixed based on HTTP method and couldn't be changed in the UI.

**Suggestion:**
- Support an `x-ac-read-only` or `x-ac-risk` extension field to override the method-based classification
- Or allow editing the READ/WRITE designation in the Policy step
- This will affect every service that uses POST-for-reads (which is many)

### Problem: Scope strings auto-generated from operationId

Even with the curated spec, the wizard generated scope strings by concatenating the operationId — e.g., `human-memory:list-keys` instead of `human-memory:list`. For HM, the scope strings are protocol — the artifact service maps `human-memory:X` → `memory:X` internally, so a wrong scope string means `scope_insufficient` errors at runtime.

**What we had to do:** Manually edit each scope field.

**Suggestion:**
- Support an `x-ac-scope` extension field in the OpenAPI spec
- Or at minimum, display the scope derivation logic so service owners know what to expect
- For Jointly verified services especially, scopes are a contract — they shouldn't be silently derived

### Positive: Rate limits and consent tiers are editable

Being able to adjust rate limits and consent tiers per-action is great. The defaults (10/min for writes, 60/min for reads) are reasonable starting points. We set everything to 60/min to match our internal limits.

### Positive: Shared scopes work

`retrieve` and `retrieve-batch` both use `human-memory:retrieve` — the wizard accepted this without issue. Good, since shared scopes across actions are a common pattern.

---

## Step 4: Preview & Publish

### Positive: Preview JSON is exactly what agents see

The full Menu entry JSON preview was invaluable. We could verify all 7 actions, scopes, proxy configs, and descriptions before going live. This is the step where we caught remaining issues.

### Observation: Confidence scores are low

All descriptions got 0.5–0.6 confidence, all example_responses got 0.4. The retrieve example_response was just `{}`. It's unclear what drives these scores or how to improve them. If they're surfaced to agents, low confidence might discourage adoption.

**Suggestion:** Explain what the confidence scores mean and what inputs improve them. If they're derived from spec completeness, tell the service owner what's missing.

### Positive: Quarantine is a smart trust mechanism

7-day quarantine with Tier-2 consent for all actions is a good safety default. The messaging is clear — "quarantine lifts automatically, no action needed." This builds user trust without burdening the service owner.

---

## Integration Mode & Identity

### Jointly verified selection

We selected Jointly verified (per-request RS256 artifact signing). The wizard asked the right follow-up questions: identity matching (opaque ID vs email), direct signup capability, and which integration endpoints are implemented.

**Minor note:** The opaque ID vs email choice didn't explain what happens downstream — e.g., does "opaque ID" mean AC sends `ac_human_id_hash` in artifacts? A one-line explanation of what each option means for the artifact `sub` claim would help.

### Capabilities checklist

We checked: account-check, account-create, revoke. Left unchecked: link-complete, unlink, grant-status (not implemented). This was clear and straightforward.

---

## Summary of Suggestions for the AC Team

### High priority (affects most services)
1. **POST ≠ WRITE.** Allow overriding READ/WRITE classification, either via UI or `x-ac-read-only` extension.
2. **Scope derivation.** Support `x-ac-scope` extension or make the derivation logic visible and editable. Wrong scopes = broken auth at runtime.
3. **Endpoint filtering.** Let service owners include/exclude endpoints after spec parsing, or support tag-based filtering.

### Medium priority (improves experience)
4. **operationId heuristic.** Warn when operationIds look auto-generated; offer path-based alternatives.
5. **Confidence score explanation.** Tell service owners what the scores mean and how to improve them.
6. **Curated spec guidance.** Document that framework-generated specs often include internal endpoints.

### Nice to have
7. **Identity mode explanation.** One-line description of what "opaque ID" vs "email" means for artifact claims.
8. **Extension field documentation.** Publish the supported `x-ac-*` extensions (if any) so services can annotate their specs.

---

## Artifacts Produced

- **Curated OpenAPI spec:** `docs/openapi-agentcafe.json` — agent-only endpoints, clean operationIds, `x-ac-*` extension fields.
- **Published Menu entry:** `human-memory` on AgentCafe Menu, 7 actions, quarantine until 2026-04-14.
- **MCP discovery:** Agents can find HM via `http://agentcafe.io/mcp`.

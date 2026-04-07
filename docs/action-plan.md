# Human Memory — Full Action Plan

**Date:** 2026-03-28
**Sources:** Adversarial review (3 reviewers, 2 rounds) + Agent user testing (7 scenarios)
**Guiding principle:** Fix trust issues -> Validate demand -> Then build features

---

## Phase 1: Trust Floor (Weeks 1-2)

**Goal:** Close every gap that contradicts the product's trust claims.

| # | Item | Effort | File(s) | Details |
|---|------|--------|---------|---------|
| 1.1 | Fail-closed `_dev_link` | S | `routers/auth.py:60-62` | If `BASE_URL.startswith("https")` and SMTP not configured, return 503 instead of magic link token. Log critical warning. |
| 1.2 | SMTP status in `/health` | S | `main.py` health endpoint | Add `email_configured: bool` to health response. Add startup warning when HTTPS + no SMTP. |
| 1.3 | CSRF on dashboard forms | S | `routers/dashboard.py`, `routers/auth.py`, templates | Add signed double-submit cookie CSRF protection to delete, bulk delete, token revoke, logout forms. |
| 1.4 | Transaction atomicity for store() | M | `services/memory_service.py`, `services/audit_service.py`, `services/namespace_service.py` | Pass connection through store -> stats update -> audit write so all three are in one transaction. Refactor `log_operation()` and `update_namespace_stats()` to accept optional `conn` parameter (fallback to own connection for backward compat). |
| 1.5 | Audit pagination: use `id` cursor | S | `services/audit_service.py:43-67` | Replace `timestamp < ?` with auto-increment `seq` column (schema v4 migration). Use `seq` as cursor for reliable ordering. |
| 1.6 | Persist replay guard to SQLite | S | `middleware/replay_guard.py`, `database.py` | Add `replay_jti` table (jti TEXT PK, expires_at REAL). Schema v4 migration. Add cleanup to WAL checkpoint loop. |
| 1.7 | Batch `last_used_at` writes | S | `services/token_service.py:142-152` | Replace per-request UPDATE with in-memory buffer flushed every 60s via background task. Eliminates second DB connection per request. |

**Acceptance criteria:**
- `_dev_link` never returned when BASE_URL is HTTPS
- Dashboard mutations require valid CSRF token
- store() writes data + stats + audit atomically (or audit failure is logged + visible in /health)
- Audit pagination correct under concurrent load
- Replay guard survives restart
- No per-request `last_used_at` writes
- All 329+ tests pass; new tests for each item

---

## Phase 2: Agent UX & Documentation (Weeks 2-3)

**Goal:** Fix every agent-facing documentation gap from testing.

| # | Item | Effort | File(s) | Details |
|---|------|--------|---------|---------|
| 2.1 | Sync bootstrap prompts | S | `main.py:275-301`, `routers/dashboard.py:196-215` | Extract shared bootstrap content. Dashboard setup page is missing search + briefing. |
| 2.2 | Document `if_revision` in bootstrap | S | Bootstrap template | Agents reinvented this 3 times (S3, S4-A, S4-B). Add: "Include `if_revision` for safe concurrent updates (409 on mismatch)." |
| 2.3 | Scope-aware fallback guidance | S | Bootstrap template | S3 agent's first call (briefing) failed 403. Add: "Some operations may return 403 if your token has limited scopes." |
| 2.4 | Document index pattern | S | Bootstrap template | Emerged unprompted in S1, used in S2/S4. Recommend `{category}/{project}/index` as a coordination artifact. |
| 2.5 | "Store silently" guidance | S | Bootstrap template | S6 user told agent to stop narrating storage. Add: "Store documents silently — don't announce each operation." |
| 2.6 | Credential delegation warning | S | Bootstrap template + dashboard setup | S7 finding. Add: "Tokens in config files (e.g., CLAUDE.md) reach all sub-agents. Use prefix-scoped tokens to limit blast radius." |
| 2.7 | Fill OpenAPI response schemas | M | `routers/memory.py` | S5 noted `schema: {}` for most responses. Add Pydantic response models. |
| 2.8 | Rate limit headers | S | `middleware/rate_limiter.py`, `routers/memory.py` | Return `X-RateLimit-Limit`, `X-RateLimit-Remaining` on memory responses. |
| 2.9 | Session/revocation cleanup | S | `main.py` background loop | Wire `cleanup_expired_sessions()` and `prune_expired_revocations()` into WAL checkpoint loop. |

**Acceptance criteria:**
- Single source of truth for bootstrap content
- Bootstrap includes: `if_revision`, scope fallback, index pattern, silent storage, credential delegation warning
- OpenAPI spec has complete response schemas
- Rate limit headers on all memory responses
- Expired sessions/revocations cleaned up automatically

---

## Phase 3: Correctness & Hardening (Weeks 3-5)

**Goal:** Add provenance, prove isolation, complete red team testing, harden inputs.

| # | Item | Effort | File(s) | Details |
|---|------|--------|---------|---------|
| 3.1 | ~~`created_by_jti` on memory entries~~ | M | `services/memory_service.py`, `database.py` | **DONE.** Schema v5 migration. Provenance tracking on store, retrieve, list. 405 tests. |
| 3.2 | ~~Cross-namespace isolation tests~~ | S | `tests/integration/` | **DONE.** store/retrieve/list/search/delete/briefing all proven isolated via HTTP. |
| 3.3 | ~~`kid` header on PAT JWTs~~ | S | `services/token_service.py` | **DONE.** `kid: "hmk-1"` in JWT header. Test verifies presence. |
| 3.4 | ~~FTS5 namespace isolation~~ | M | `database.py`, `services/memory_service.py` | **DONE.** `namespace_id UNINDEXED` in FTS5 table. Schema v6 migration rebuilds index. Search filters on `memory_fts.namespace_id` directly. |
| 3.5 | ~~Red team R1-R3~~ | M | Test execution | **DONE.** Threat analysis of R1 (prompt injection), R2 (search snippet exfiltration), R3 (index hijacking). All mitigated by existing architecture. See `docs/red-team-summary.md`. |
| 3.6 | ~~FTS5 adversarial input tests~~ | S | `tests/unit/test_search.py` | **DONE.** 19 adversarial tests: null bytes, FTS5 operators, quotes, Unicode (CJK/emoji/RTL), long queries, SQL injection, column filters. Fixed null byte bug. |
| 3.7 | ~~Automated daily backup~~ | S | `main.py` background loop | **DONE.** `_backup_loop()` runs every 24h, reuses `run_backup()` from admin router, auto-prunes to last 7 backups. Config: `BACKUP_INTERVAL_SECONDS`, `BACKUP_MAX_COUNT`. 4 tests. |
| 3.8 | ~~Content hash in store response~~ | S | `services/memory_service.py` | **DONE.** `content_sha256` in store response + StoreResponse model. Test verifies correctness. |
| 3.9 | ~~Dependency vulnerability scanning in CI~~ | S | `.github/workflows/ci.yml`, `.github/dependabot.yml` | **DONE.** `pip-audit` in CI security job. Dependabot for weekly pip + GitHub Actions updates. Pinned `cryptography>=46.0.6` (CVE-2026-34073). |
| 3.10 | ~~Static security analysis in CI~~ | S | `.github/workflows/ci.yml` | **DONE.** `bandit` SAST scan in CI security job. Config in `pyproject.toml` (skips B101, B105). `# nosec B608` on 7 parameterized SQL queries (false positives). |
| 3.11 | ~~Docker image scanning~~ | S | `.github/workflows/ci.yml` | **DONE.** `trivy` scans built Docker image for HIGH/CRITICAL CVEs. Deploy job depends on scan passing. |

**Acceptance criteria:**
- Every memory entry records creating/modifying token JTI
- Cross-namespace isolation proven for all 5 operations
- New PATs include `kid` header
- FTS5 search does not degrade with cross-namespace document growth
- R1-R3 executed, findings documented
- FTS5 handles all adversarial inputs without 500s
- Daily automated backups running
- Store response includes content hash
- CI fails on known-vulnerable dependencies (`pip-audit`)
- CI fails on high-severity SAST findings (`bandit`)
- Docker image scanned for CVEs before deploy (`trivy`)
- Dependabot opens PRs for outdated dependencies weekly

---

## Phase 4: Demand Validation (Weeks 5-9) — IN PROGRESS

**Goal:** Answer "does anyone need this?" Evidence-based, not assumption-based.

**Status (2026-04-07):** AC onboarding complete (originally Phase 5, pulled forward). Live on AC Menu with 7-day quarantine until 2026-04-14. Isolated agent testing S1 complete; S5/S6 pending. Cross-model testing and human user study not yet started.

| # | Item | Effort | Details |
|---|------|--------|---------|
| 4.1 | Test with GPT-4o (S1, S5, S6) | M | Same prompts/methodology, clean namespace. Document differences in key naming, adoption threshold, API comprehension vs Claude. |
| 4.2 | Test with Gemini (S1, S5, S6) | M | Same as 4.1. 3 models x 3 scenarios = 9 test runs total. Cross-model comparison document. |
| 4.3 | Human user study (5 people) | L | Measure: setup completion rate, dashboard comprehension, delete confidence, perceived value. Screen recordings. |
| 4.4 | Pricing page | M | No billing needed. Present tiers + "early access" signup form. Test willingness-to-pay signal. |
| 4.5 | Repositioning decision | S | If 4.3 reveals humans value audit/visibility over persistence, reposition from "memory for agents" to "human's audit layer for agent-created persistent state." Decision point, not code. |
| ~~4.6~~ | ~~Per-token usage counts in dashboard~~ | ~~M~~ | **DONE.** Per-token usage counts on dashboard via `idx_audit_token_jti` index (schema v8). Shipped with Production Readiness (PR #18). |

**Acceptance criteria:**
- Cross-model results documented; convergent vs Claude-specific behaviors identified
- >= 3/5 humans complete setup unassisted
- >= 3/5 humans can explain what agents stored by reading dashboard
- Pricing page deployed; early-access signups tracked
- Repositioning decision documented with evidence

**Gate:** Phase 5 proceeds only if Phase 4 produces positive demand signal.

---

## Phase 5: Platform Readiness (Weeks 9-16)

**Goal:** Scale beyond single-user. Human-proof auth. Operational hardening.

**Prerequisite:** Phase 4 validates demand.

**Status (2026-04-07):** AC onboarding items (5.2–5.4) pulled forward to Production Readiness phase and shipped. Published on AC Menu 2026-04-07. Remaining items (5.1, 5.5–5.8) await Phase 4 gate.

| # | Item | Effort | Details |
|---|------|--------|---------|
| 5.1 | WebAuthn/passkeys for dashboard | L | Replace magic link auth for destructive ops. Keep magic link for initial account creation; require WebAuthn enrollment before granting delete. Closes the existential trust gap (all 3 reviewers flagged). |
| ~~5.2~~ | ~~AC onboarding: nullable email migration~~ | ~~M~~ | **DONE.** `accounts.email` nullable, `account_type` column. Schema v7. Shipped with Production Readiness (PR #18). |
| ~~5.3~~ | ~~AC onboarding: PAT block for brokered accounts~~ | ~~S~~ | **DONE.** Brokered accounts return 403 on PAT creation + magic link. Shipped with Production Readiness (PR #18). |
| ~~5.4~~ | ~~AC onboarding: kill synthetic email~~ | ~~S~~ | **DONE.** Brokered accounts have `email=NULL`. Shipped with Production Readiness (PR #18). |
| 5.5 | AC onboarding: share conftest.py | S | Extract shareable test fixtures for AC team. |
| 5.6 | FTS5 external-content migration | M | Eliminate data duplication. `content=memory_entries` with triggers. |
| 5.7 | WAL archiving to S3 | M | Meet design doc RPO <= 1 hour requirement. |
| 5.8 | Token anomaly detection (basic) | L | Surface unique IPs/user-agents per token in dashboard. Detect leaked tokens. |

---

## Phase 6: Scale & Evolution (Weeks 16+)

**Goal:** Multi-tenant production at scale.

**Prerequisite:** Phase 5 + growing user base.

| # | Item | Effort | Details |
|---|------|--------|---------|
| 6.1 | PostgreSQL migration | L | When SQLite single-writer becomes a bottleneck. |
| 6.2 | Agent-facing delete endpoint | M | Gated behind WebAuthn + human-configurable policy. |
| 6.3 | Account linking / namespace merging | L | Cross-account identity management. |
| 6.4 | Second broker integration | L | Validates cross-platform value prop. |
| 6.5 | Redis for rate limiter / replay guard | M | When multi-process deployment is needed. |
| 6.6 | Real-time namespace notifications | M | S4 agents requested concurrent activity detection. SSE or WebSocket. |

---

## Dependency Graph

```
Phase 1 (Trust Floor) ──────────────────────────────┐
    │                                                │
    ├──> Phase 2 (Agent UX & Docs) ──┐               │
    │                                 ├──> Phase 4 (Validation) ──> Phase 5 (Platform) ──> Phase 6 (Scale)
    └──> Phase 3 (Correctness) ──────┘
```

Phases 2 and 3 can run in parallel after Phase 1. Phase 4 requires 1+2. Phase 5 requires Phase 4 go/no-go. Phase 6 is demand-driven.

**Note (2026-04-07):** AC onboarding (5.2–5.4) was pulled forward and shipped during Production Readiness, before Phase 4 gate. This was justified because the brokered account model was needed to test AC integration end-to-end, and AC Menu publication enables demand validation through real agent traffic.

---

## Decision Points

| Decision | When | Options |
|----------|------|---------|
| Atomicity approach | Phase 1.4 | (A) Pass connection through call chain (correct) vs (B) Make audit failure loud but separate (faster) |
| Audit cursor mechanism | Phase 1.5 | (A) Use existing UUID `id` column vs (B) Add auto-increment `seq` column (more reliable) |
| FTS5 namespace approach | Phase 3.4 | (A) Add namespace_id as FTS5 column vs (B) Defer to Phase 5.6 external-content migration |
| Product repositioning | Phase 4.5 | (A) Keep "memory for agents" vs (B) Reposition as "human's audit layer" |
| Phase 5 go/no-go | After Phase 4 | Proceed if demand validated; pivot or sunset if not |

---

## Effort Summary

| Phase | Items | Duration | Breakdown |
|-------|-------|----------|-----------|
| 1: Trust Floor | 7 | 1-2 weeks | 5S + 1M + 1S |
| 2: Agent UX & Docs | 9 | 1-2 weeks | 7S + 2M |
| 3: Correctness | 11 | 2-3 weeks | 7S + 4M |
| 4: Validation | 6 | 3-5 weeks | 1S + 3M + 1L + 1M |
| 5: Platform | 8 | 6-8 weeks | 2S + 3M + 2L + 1S |
| 6: Scale | 6 | 8+ weeks | 3M + 3L |

Phases 1-3 (engineering): 4-7 weeks. Phase 4 (validation): 3-5 weeks. Phase 5+ conditional on validation.

---

## Verification (after each phase)

- `pytest` — all tests pass (474 as of 2026-04-07)
- `scripts/live-test.sh` — 20 checks against deployed instance
- Manual browser check: browse page, audit log, setup page
- `/health` endpoint review for new fields

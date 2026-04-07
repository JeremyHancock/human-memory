# Human Memory — Roadmap

**Date:** 2026-04-07
**Author:** Jeremy + Claude (strategic analysis)
**Replaces:** Scattered TODOs across CLAUDE.md, MEMORY.md, action-plan.md, strategic-direction.md
**Previous plan:** `docs/action-plan.md` (2026-03-28) — retains historical value but this document is now the single source of truth for open work.

---

## Where We Are

v1.0.0. Live at memory.agentcafe.io. Published on the AgentCafe Menu. 474 tests. CI/CD with security scanning. Auto-deploy on push to main.

The engineering is done. The product is unproven.

We built three phases of trust/correctness/UX improvements in 10 days, pulled AC onboarding forward from Phase 5, and shipped. The action plan's guiding principle — "fix trust issues → validate demand → then build features" — got us here. The trust floor is solid. Now the question changes from "is it safe?" to "does anyone want it?"

---

## Strategic Assessment

### What AC Publication Changes

The original Phase 4 was designed around controlled experiments: harness testing with 3 models, a 5-person user study, a pricing page. These are still valuable, but AC publication introduces something the plan didn't account for: **organic agent traffic from a live marketplace.**

This changes the dynamics:

- **Controlled testing** (harness S5/S6, cross-model) answers: "Can agents use the API?" — a capability question.
- **AC organic traffic** answers: "Do agents choose to use HM?" — a demand question.
- **Human user study** answers: "Do humans value what agents stored?" — the trust question.

The capability question is the least important of the three. S1 already showed Claude adopts HM organically. Whether GPT-4o or Gemini can too is interesting but secondary — if real agents through AC are using HM, we have our answer.

**Recommendation:** Deprioritize controlled harness testing (4.1/4.2). Elevate AC traffic monitoring and human user study. Run S5/S6 if credits appear, but don't block on them.

### The Risk That Matters Now

Every adversarial reviewer flagged email-only auth as the #1 trust gap. WebAuthn was deferred behind Phase 4 demand validation — the logic being "don't invest in human-proof login if nobody uses the service." But now we're live on AC. Real humans could be using this within days.

The calculus:
- **Probability of exploit:** Low. Magic links over HTTPS to a personal email are reasonable security for an early-stage service.
- **Impact of exploit:** High. Someone deleting another person's stored agent memories is exactly the trust violation HM promises to prevent.
- **Reputational cost:** Extremely high. HM's entire value proposition is "you control your data." A breach of that promise during first impressions is probably fatal.

**Recommendation:** WebAuthn doesn't need to block launch (it didn't), but it needs a trigger: **when the first non-Jeremy human account is created, WebAuthn becomes the top priority.** Not Phase 5. Not "after demand validation." Immediately.

### What Breaks First

We've never tested under concurrent load. But here's why I think it won't matter for a while:

SQLite WAL handles concurrent reads well. Writes are single-threaded but each store is a few milliseconds. An agent doing 60 stores/minute (our rate limit) is roughly 1 write/second — SQLite can handle hundreds per second. The bottleneck will be elsewhere.

**What actually breaks first:**
1. **Ops failure nobody notices.** The droplet reboots, Caddy cert renewal fails, disk fills up, or the daily backup grows unbounded. We have Docker healthchecks (30s interval) but they only restart containers — nobody gets paged.
2. **Debugging across the AC boundary.** An agent reports "my store failed" and we have no way to correlate AC's side with our audit log. We log artifact JTIs on validation, but there's no shared trace ID.
3. **Quarantine fatigue.** During the 7-day quarantine, every HM operation needs human approval. If an agent does briefing → list → retrieve → store in one workflow, that's 4 approval prompts. Humans will either approve-all or give up. Neither is the experience we want.

### Known Gaps

| Gap | Severity | When it matters |
|-----|----------|----------------|
| No alerting | High | Now — if the service goes down during quarantine, agents fail silently |
| No WebAuthn | High | When first non-Jeremy user signs up |
| No AC end-to-end test | High | Now — we've never tested an actual AC artifact through their proxy |
| WAL archiving (RPO > 1 hour) | Medium | When we have data we can't afford to lose |
| No load testing | Medium | When concurrent users appear |
| FTS5 data duplication | Low | When storage costs matter |
| No cross-boundary tracing | Medium | When debugging agent issues through AC |
| Shared conftest for AC team | Low | When AC wants to run their own integration tests |

### Unknown Gaps

These are things we don't know that we don't know, but can make educated guesses about:

1. **AC proxy behavior.** We implemented for `X-AgentCafe-Authorization` header. Does AC actually send it there? Does the proxy preserve request bodies byte-for-byte (needed for request_hash validation)? We'll find out when quarantine lifts, but a smoke test before then would prevent embarrassing 401s.

2. **Agent discovery quality.** Our Menu entry descriptions are good, but will agents actually find and select HM from the Menu? The "confidence" scores from the wizard were 0.5-0.6 — meaning the platform isn't fully confident in its own understanding of our service. This could affect ranking/recommendation.

3. **Quota exhaustion patterns.** 100MB / 10K documents sounds generous, but we have no data on how fast agents fill namespaces. An agent that stores every conversation turn could hit limits quickly. We'd want to see real usage patterns before adjusting.

4. **Quarantine UX.** AC's quarantine requires human approval for every action. HM operations are naturally chatty (briefing → list → retrieve → store). Will humans tolerate 4+ approval prompts per agent task? If not, will they learn about HM during quarantine at all, or will agents skip it because it's too high-friction?

### Known Opportunities

1. **AC organic traffic.** We're discoverable. Agents can find us. This requires zero effort from us.
2. **The bootstrap pattern is unique.** No other agent memory service self-onboards agents with a single GET call. This is a genuine differentiator.
3. **The human dashboard.** Every other "agent memory" solution is invisible to the human. Ours isn't. This matters for trust.
4. **The briefing pattern.** Agents that call briefing first are dramatically more coherent across sessions. This is novel agent behavior that HM enables.
5. **MCP endpoint.** Any MCP-capable agent can connect directly, not just through AC. This is a second distribution channel we already have.

### Unknown Opportunities

1. **What will agents actually store?** S1 showed project docs and index documents. Real-world agents might discover completely different use cases — task queues, preference learning, cross-session context. The audit log will tell us.
2. **Enterprise use case.** Companies running internal agents might want private HM deployments. We're self-hostable by design.
3. **Cross-agent coordination.** Multiple agents sharing a namespace could coordinate through stored documents. Not designed for, but possible.
4. **AC referral to standalone.** Being on the Menu could drive awareness → direct signups at memory.agentcafe.io with PATs.

---

## Priority Order

### Tier 0 — Before Quarantine Lifts (by 2026-04-14)

These are cheap, high-value actions that prevent embarrassment when real traffic arrives.

#### 0.1 — AC End-to-End Smoke Test

**What:** Make at least one request through AC's actual proxy to each HM endpoint. Not our test suite — a real request through their infrastructure.

**How:**
1. Point an MCP-compatible agent at `http://agentcafe.io/mcp`
2. Have it discover Human Memory on the Menu
3. Have it call `bootstrap`, then `briefing`, then `store`, then `retrieve`
4. Verify each request hits our server (check audit log for the artifact JTI)

**What we're validating:**
- AC sends the artifact JWT in `X-AgentCafe-Authorization` (our auth middleware routes on this header)
- Request body arrives byte-for-byte identical (needed for `request_hash` validation in artifact service)
- Our scope strings (`human-memory:store`, etc.) match what AC puts in the artifact
- The quarantine prompt actually appears for the human (confirms AC's Tier-2 enforcement works)

**Done when:** All 4 operations succeed through AC's proxy and appear in our audit log with an AC-issued JTI (not a PAT JTI).

**Effort:** S (1-2 hours). **Blocked by:** Nothing — can do today.

#### 0.2 — Basic Uptime Alerting

**What:** Get notified when the service goes down. Docker healthchecks restart containers but don't tell anyone.

**How (pick one):**
- **Simplest:** UptimeRobot free tier — monitor `https://memory.agentcafe.io/health`, alert via email/SMS on non-200. 5-minute check interval. Zero code.
- **DIY:** Cron on a separate machine (or GitHub Action on schedule) that curls `/health` and sends an alert via Resend (we already have the API key) on failure.

**Done when:** You receive an alert within 10 minutes of the service going down.

**Effort:** S (30 minutes for UptimeRobot, 1-2 hours for DIY). **Blocked by:** Nothing.

#### 0.3 — Verify Backup Is Running

**What:** Confirm the automated daily backup loop is actually producing files on the droplet.

**How:**
1. `ssh root@<your-server-ip>`
2. `docker exec human-memory ls -la /app/data/backups/`
3. Verify: files exist, most recent is < 24 hours old, multiple backups present (pruning to 7 is working)
4. Check Docker logs for backup loop entries: `docker logs human-memory 2>&1 | grep backup`

**Done when:** Backups confirmed present and recent. If not, diagnose and fix.

**Effort:** S (15 minutes). **Blocked by:** Nothing.

---

### Tier 1 — Demand Signal

The goal: answer "does anyone want this?" with evidence, not assumptions.

#### 1.1 — AC Traffic Instrumentation

**What:** We need to see what's happening. Build a simple analytics view from our existing audit log.

**How:** New admin endpoint `GET /admin/analytics` (or a standalone script) that queries the audit_log table and returns:
- Unique namespaces active in last 24h / 7d / 30d (growth signal)
- Operation counts by type for each period (engagement signal)
- Error rate by error code (developer experience signal — are agents hitting 403s? 413s? 422s?)
- Operations by `issuer_id` = `"agentcafe"` vs PAT-based (AC vs direct traffic split)
- Top 5 most active namespaces by operation count (concentration signal)

No new tables or infrastructure. Pure SQL aggregations over the existing audit_log.

**Done when:** Running against production and producing a readable report. Can be a script run manually at first — automate later.

**Effort:** M (half day). **Blocked by:** Tier 0 (service should be verified working first).

#### 1.2 — Human User Study

**What:** The most important demand signal. 5 people who are not Jeremy try HM end-to-end. This answers the trust question: do humans value what agents stored?

**Preparation:**
1. Write a study script: tasks to complete, questions to answer, things to observe
2. Identify 5 participants — mix of technical and non-technical, mix of agent users and non-users
3. Give each participant a fresh account (magic link signup)
4. Have them configure an agent with an HM PAT (use the setup guide)
5. Let the agent work for 15-30 minutes on a real task
6. Ask participants to explore the dashboard and explain what happened

**Metrics to capture:**
- Setup completion rate (can they get from signup to working agent?)
- Setup time (how long does it take?)
- Dashboard comprehension ("what did your agent store?" — can they answer correctly?)
- Delete confidence ("would you feel comfortable deleting something?" — do they trust the UI?)
- Perceived value (1-5 scale + open-ended: "would you use this again?")
- Screen recordings if participants consent

**Done when:** 5 studies completed, results documented with metrics above.

**Effort:** L (1-2 weeks including recruitment, scheduling, running, analysis). **Blocked by:** Nothing, but 1.1 should be in place first so we can see what the study agents are doing server-side.

#### 1.3 — Repositioning Decision

**What:** Based on data from 1.1 and 1.2, decide the product's identity.

**Options:**
- **(A) "Memory for agents"** — current positioning. Agents are the primary user. Humans are the trust layer.
- **(B) "Human audit layer for agent data"** — reposition. Humans are the primary user. Agents are the data source. Dashboard is the product, not the API.
- **(C) "Developer tool for agent builders"** — reposition toward developers who build agents: "add persistent memory to your agent in 5 minutes."

**Decision inputs:**
- User study: did humans engage with the dashboard, or did they not care what agents stored?
- AC traffic: are agents using HM organically, or is it being ignored?
- Participant feedback: what did they find valuable? The memory? The visibility? The control?

**Done when:** One of the three positions is chosen and documented with supporting evidence.

**Effort:** S (1-2 hours of analysis and writing, but depends on 1.1 + 1.2 being complete).

#### 1.4 — Pricing Page

**What:** Test willingness-to-pay. No billing integration. Present tiers + "get early access" form.

**How:**
1. Design 2-3 tiers (free tier + paid tiers) based on namespace quota, document limits, backup frequency
2. Build a static pricing page at `/pricing` or as a section of the landing page
3. Include an email signup form ("Get early access to the paid tier")
4. Track signups as a demand signal

**Done when:** Page deployed, signups being collected.

**Effort:** M (1-2 days). **Blocked by:** 1.3 (positioning decision shapes the pricing story).

#### 1.5 — Cross-Model Harness Testing

**What:** Run the agent harness with GPT-4o and Gemini to answer "does HM work for non-Claude agents?"

**How:**
1. Run S1, S5, S6 with `openai/gpt-4o` via OpenRouter (3 runs)
2. Run S1, S5, S6 with `google/gemini-2.5-pro` via OpenRouter (3 runs)
3. Run remaining S5, S6 with `anthropic/claude-sonnet-4` (2 runs, S1 already done)
4. 8 total runs. Document: adoption speed, API comprehension, error patterns, key naming conventions
5. Write cross-model comparison document

**Done when:** All 8 runs complete, comparison document written.

**Effort:** M (2-3 days including analysis). **Blocked by:** OpenRouter credits. Run whenever credits are available — don't block other work.

#### Demand Gate

**Tier 2 proceeds only if Tier 1 produces a positive demand signal.**

"Positive" means at least ONE of:
- AC agents are using HM organically (visible in 1.1 instrumentation)
- >= 3/5 humans in user study (1.2) rate perceived value at 4+ out of 5
- Early access signups (1.4) show unprompted interest

"Negative" means ALL of:
- Zero organic AC traffic after 30 days post-quarantine
- < 2/5 humans see value in user study
- No early access interest

If negative: pause development, write a post-mortem, decide whether to pivot or sunset.

---

### Tier 2 — Trust Hardening

If demand is validated, harden for real users. Items have triggers — some may fire before the formal demand gate if real users appear.

#### 2.1 — WebAuthn/Passkeys for Dashboard

**Trigger:** First non-Jeremy human account created.

**What:** Replace magic link as the sole auth mechanism for destructive operations (delete, bulk delete, token revoke). Keep magic link for initial signup. Require WebAuthn enrollment before granting delete capability.

**Scope:**
- Add WebAuthn registration flow (post-login prompt, like AC's passkey page)
- Add WebAuthn challenge on delete/bulk-delete/token-revoke
- Keep magic link for login (but flag account as "unverified" until passkey enrolled)
- Dashboard shows "Set up a passkey to enable delete" prompt for unverified accounts

**Done when:** Destructive dashboard operations require passkey. Magic link login still works for read-only dashboard access.

**Effort:** L (1-2 weeks). Python WebAuthn libraries exist (py_webauthn). Schema migration for credential storage.

#### 2.2 — WAL Archiving to S3

**Trigger:** First non-Jeremy user with data worth protecting.

**What:** Meet the design doc's RPO <= 1 hour requirement. Currently RPO is ~24 hours (daily backup).

**Scope:**
- Checkpoint WAL every hour (already doing 5-min PASSIVE; add hourly TRUNCATE)
- Upload checkpoint to S3-compatible storage (DigitalOcean Spaces or AWS S3)
- Retention policy: 24 hourly + 7 daily + 4 weekly
- Add `last_archive` timestamp to `/health`
- Document restore procedure and test it

**Done when:** Hourly archives arriving in S3, restore tested from a fresh droplet.

**Effort:** M (2-3 days).

#### 2.3 — Production Monitoring & Alerting

**Trigger:** Growing user base (> 5 active namespaces).

**What:** Graduate from "curl /health" to real observability.

**Scope:**
- Structured log shipping to an aggregator (Datadog free tier, Grafana Cloud, or self-hosted Loki)
- Dashboard: request rate, error rate, latency p50/p95/p99, storage growth
- Alerts: 5xx spike, disk > 80%, no backup in 25 hours, cert expiry < 7 days
- Per-namespace usage dashboard (derived from audit log)

**Done when:** You can see HM's operational state in a browser and get paged on failures.

**Effort:** M (2-3 days for setup, ongoing tuning).

#### 2.4 — FTS5 External-Content Migration

**Trigger:** Storage efficiency matters (DB > 500MB or storage costs become non-trivial).

**What:** FTS5 currently duplicates all document content. External-content mode (`content=memory_entries`) eliminates this.

**Scope:**
- Schema migration: rebuild FTS5 table with `content=memory_entries`
- Add triggers for INSERT/UPDATE/DELETE to keep FTS in sync
- Migration-path test from current schema
- Verify search still works (same queries, same results)

**Done when:** FTS5 uses external content, all search tests pass, storage reduced.

**Effort:** M (1-2 days).

#### 2.5 — Token Anomaly Detection

**Trigger:** Multi-user with tokens in the wild.

**What:** Surface per-token usage patterns in the dashboard to detect leaked or compromised tokens.

**Scope:**
- Track unique source IPs per token (new table or audit log query)
- Track unique user-agents per token
- Dashboard: per-token usage card showing IP diversity, geographic spread, usage pattern
- Alert threshold: configurable (e.g., > 5 unique IPs in 24h)

**Done when:** Dashboard shows per-token usage patterns. No automated action — human decides.

**Effort:** L (1 week).

#### 2.6 — Share conftest.py with AC Team

**Trigger:** AC asks for it.

**What:** Extract reusable test fixtures from our conftest.py for AC to use in their service integration tests.

**Scope:**
- Extract: isolated DB setup, key generation, test client factory, authed_client helper
- Package as a standalone file or small pip-installable module
- Document: how to use, what it provides, what AC needs to adapt

**Done when:** AC has a working test fixture they can import.

**Effort:** S (half day).

---

### Tier 3 — Scale

Only relevant with a growing user base. Items listed in rough priority order.

#### 3.1 — PostgreSQL Migration
When SQLite single-writer becomes a bottleneck (concurrent stores from multiple namespaces contending). Flag-day migration with tested restore procedure. **Effort:** L.

#### 3.2 — Agent-Facing Delete Endpoint
Expose `POST /memory/delete` in the agent API. Gated behind WebAuthn (2.1) — human must have passkey enrolled, and agent delete requires a revocable per-key permission. **Effort:** M.

#### 3.3 — Account Linking / Namespace Merging
Allow a human with both a direct account and an AC-brokered account to merge namespaces. Complex identity management. **Effort:** L.

#### 3.4 — Second Broker Integration
Onboard a second broker (not AC) to validate the multi-issuer architecture. Proves HM isn't AC-coupled. **Effort:** L.

#### 3.5 — Redis for Rate Limiter / Replay Guard
Replace in-memory rate limiter and replay guard with Redis when multi-process deployment is needed (multiple uvicorn workers or multiple containers). **Effort:** M.

#### 3.6 — Real-Time Namespace Notifications
SSE or WebSocket endpoint for agents to subscribe to namespace changes. S4 agents requested concurrent activity detection. **Effort:** M.

---

## Dependencies

```
Tier 0 (smoke test, alerting, backup check)
  │
  └──> Tier 1 (demand signal)
         │
         ├── 1.1 (instrumentation) ──┐
         │                           ├──> 1.3 (repositioning) ──> 1.4 (pricing)
         └── 1.2 (human study) ──────┘
         │
         └── 1.5 (cross-model) — independent, run whenever credits available
         │
         ▼
       DEMAND GATE (positive signal from 1.1 OR 1.2 OR 1.4)
         │
         ▼
       Tier 2 (trust hardening) — items have independent triggers
         │
         ├── 2.1 (WebAuthn) ──> 3.2 (agent-facing delete)
         ├── 2.2 (WAL archiving) — independent
         ├── 2.3 (monitoring) — independent
         ├── 2.4 (FTS5) — independent
         ├── 2.5 (anomaly detection) — independent
         └── 2.6 (conftest) — independent
         │
         ▼
       Tier 3 (scale) — demand-driven, 3.2 depends on 2.1
```

**Critical path:** AC smoke test → instrumentation → human study → repositioning decision → demand gate.

Everything else is parallelizable or trigger-based.

---

## What's Explicitly Deferred

These items are not on any tier. They will be reconsidered if the landscape changes.

| Item | Why deferred |
|------|-------------|
| Namespace migration / wipe | No multi-tenant need yet |
| Account linking / merging | Single broker, no identity conflicts |
| Agent-facing delete | Gated behind WebAuthn (Tier 2.1) |
| Version history / blob support | No demonstrated need |
| TTL / retention policies | No demonstrated need |

---

## How This Replaces the Old Sources

| Old source | Disposition |
|------------|-------------|
| `docs/action-plan.md` | Historical record of the original plan. Phases 1-3 completion markers remain accurate. Phase 4-6 items are mapped to Tiers 1-3 above with `Original #` column. |
| `CLAUDE.md` "Active Roadmap" | Should point here |
| `CLAUDE.md` "What's Deferred" | Consolidated into "What's Explicitly Deferred" above |
| `MEMORY.md` "Pending To-Do" | Should point here |
| `docs/design/strategic-direction.md` "Phase 3+" | Covered by Tier 3 above |

---

## Ordered Backlog

This is the "do this, then this, then this" list. Strict order. When you sit down to work, pick the top unchecked item.

Items marked with ⧗ are blocked on an external dependency. Skip to the next unblocked item and come back.

### Active Sprint (before quarantine lifts — 2026-04-14)

- [ ] **B-01:** AC end-to-end smoke test (0.1). Point agent at `agentcafe.io/mcp`, call bootstrap → briefing → store → retrieve through AC proxy. Verify artifact JTIs in audit log.
- [ ] **B-02:** Verify backups running on droplet (0.3). SSH in, check `/app/data/backups/`, confirm < 24h old.
- [ ] **B-03:** Set up uptime alerting (0.2). UptimeRobot free tier on `https://memory.agentcafe.io/health`. Verify alert fires by stopping containers briefly.

### Demand Validation Sprint

- [ ] **B-04:** Build AC traffic analytics endpoint or script (1.1). SQL over audit_log: unique namespaces, op counts, error rates, AC vs PAT split. Run against prod, save first baseline.
- [ ] **B-05:** Design human user study (1.2). Write study script: tasks, questions, metrics, recording consent form. Identify 5 participants.
- [ ] **B-06:** Run human user study (1.2). 5 sessions. Collect: setup time, completion rate, dashboard comprehension, delete confidence, perceived value (1-5), open-ended feedback.
- [ ] **B-07:** Analyze study results + AC traffic data. Write findings document.
- [ ] **B-08:** Make repositioning decision (1.3). Choose positioning (A/B/C) based on 1.1 + 1.2 data. Document with evidence.
- [ ] **B-09:** Build pricing page (1.4). Design tiers, build page, add early-access signup form. Deploy.
- [ ] ⧗ **B-10:** Run cross-model harness tests (1.5). S1/S5/S6 x GPT-4o + Gemini + remaining Claude runs. Write comparison doc. *Blocked on: OpenRouter credits.*

### Demand Gate

- [ ] **B-11:** Evaluate demand gate. Review data from B-04 through B-10. Decide: proceed to Tier 2, pivot, or sunset. Document decision.

### Trust Hardening Sprint (only after B-11 = proceed)

- [ ] **B-12:** WebAuthn/passkeys (2.1). Registration flow, challenge on destructive ops, schema migration for credentials. *May trigger earlier — see Tier 2.1 trigger.*
- [ ] **B-13:** WAL archiving to S3 (2.2). Hourly checkpoint + upload, retention policy, restore test.
- [ ] **B-14:** Production monitoring (2.3). Log shipping, dashboards, alerts.
- [ ] **B-15:** FTS5 external-content migration (2.4). Schema migration, triggers, verify search.
- [ ] **B-16:** Token anomaly detection (2.5). Per-token IP/UA tracking, dashboard card.
- [ ] **B-17:** Share conftest.py with AC (2.6). Extract fixtures, document, deliver.

### Scale Sprint (only when user base demands it)

- [ ] **B-18:** PostgreSQL migration (3.1)
- [ ] **B-19:** Agent-facing delete endpoint (3.2) — requires B-12
- [ ] **B-20:** Account linking / namespace merging (3.3)
- [ ] **B-21:** Second broker integration (3.4)
- [ ] **B-22:** Redis for rate limiter / replay guard (3.5)
- [ ] **B-23:** Real-time namespace notifications (3.6)

### Trigger-Based Items

These items jump the queue when their trigger fires, regardless of backlog position:

| Item | Trigger | Jumps to |
|------|---------|----------|
| B-12 (WebAuthn) | First non-Jeremy account created | Top of backlog |
| B-13 (WAL archiving) | First non-Jeremy user with stored data | After current item |

---

## Decision Log

Decisions made in this document that differ from the original action plan:

| Decision | Original plan | This document | Rationale |
|----------|--------------|---------------|-----------|
| AC onboarding timing | Phase 5 (after demand validation) | Done (pulled forward) | Enables demand validation through real traffic |
| Harness testing priority | Phase 4 items 4.1/4.2 (high priority) | Tier 1.5 (lower priority) | AC organic traffic provides stronger demand signal than controlled tests |
| AC instrumentation | Not in original plan | Tier 1.1 (high priority) | Can't validate demand if we can't see it |
| WebAuthn trigger | Phase 5 (after Phase 4 gate) | Tier 2.1 with trigger: first non-Jeremy user | Risk calculus changes once real humans use the service |
| Monitoring/alerting | Not in original plan | Tier 0.2 + Tier 2.3 | Basic alerting is a prerequisite for running a live service |

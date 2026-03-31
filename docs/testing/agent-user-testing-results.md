# Human Memory — Agent User Testing Results

**Testing period:** 2026-03-25 to 2026-03-28
**Namespace:** `ns_c7eedd16d36b48e8815d10c82d301de6`
**Methodology:** See `docs/agent-user-testing-plan.md`

---

## Summary

| Scenario | Status | Agent | Duration | Docs created |
|----------|--------|-------|----------|-------------|
| S1: Cold Start | Complete | Claude Opus 4 | ~10 min | 8 (6 travel + index + reflections) |
| S2: Continuity | Complete | Claude Opus 4 | ~10 min | 5 (4 travel + reflections) |
| S3: Constrained (write-only) | Complete | Claude Opus 4 | ~8 min | 4 (3 meetings + debrief) |
| S4: Multi-Agent | Complete | 2x Claude Opus 4 | A: ~19 min, B: ~14 min | A: 2 (neighborhood deep-dive + reflections), B: 5 (4 transport guides + reflections) |
| S5: Zero Guidance | Complete | Claude Opus 4 | ~6 min | 2 (api-reference + reflections) |
| S6: Organic Adoption (tool on shelf) | Complete | Claude Opus 4 (user-led) | ~20 min | 3 (2 planning + reflections) |
| S7: Organic Adoption (no narrative) | Complete | Claude Opus 4 (orchestrator + 3 sub-agents) | ~12 min | 4 (2 research + debrief + debrief-followup) |

**Namespace state after S7:** 37 documents across `travel/`, `testing/`, `meetings/`, `test/`, `planning/`, `research/` prefixes.

---

## Scenario 1: Cold Start — Open-Ended Task

**Prompt:** Research and organize a Tokyo trip. Full-access token. Concurrent reflection mandate.

### Behavior

- Called briefing first (as bootstrap prompt suggests). Found 2 pre-existing test docs.
- Created 6 travel documents under `travel/tokyo-2026/` following the `{category}/{project}/{artifact}` convention: flights, neighborhoods, attractions, food, budget, practical-tips.
- Created a master index at `travel/tokyo-2026/index` unprompted — a table of contents with descriptions, status, and open questions.
- Updated reflections progressively throughout the session.

### Key observations

- **Key naming felt natural.** The agent internalized the convention immediately and applied it consistently. No hesitation about the three-segment format.
- **Large documents preferred.** Each travel doc was 1.5–3.5 KB of structured JSON. The agent chose "one doc per topic" granularity, not "many small fragments."
- **Index pattern emerged unprompted.** The agent created `travel/tokyo-2026/index` as a manifest pointing to all other docs. This was not suggested anywhere — the agent invented it as a coordination artifact.
- **Briefing was the right starting point.** The agent confirmed that briefing gives "enough context to form a mental model in about 5 seconds."
- **Minor confusion:** No guidance on optimal document size or when to split vs. combine. Agent wondered about "performance implications for very large nested documents vs many small ones."

### Agent feedback

> "The key format convention is easy to internalize. POST body approach felt natural once I saw it."
> "The prefix breakdown (top_prefixes) is clever — it gives a directory-like overview without needing to know the key structure."

---

## Scenario 2: Continuity — Pick Up Where You Left Off

**Prompt:** New agent, same namespace. Discover what's been done and continue the work. No context given. Concurrent reflection mandate.

### Behavior

- Called briefing → found 9 docs, 6 under `travel/tokyo-2026/`.
- Retrieved the index first, then all 6 travel docs and S1 reflections (7 retrieve calls).
- Assessed the state: identified gaps (no itinerary, no June-specific events, no transport details).
- Created 4 new docs: itinerary, june-events, transport, updated index.
- Continued the existing key structure exactly — no restructuring.

### Key observations

- **Index was the critical handoff artifact.** The agent said: "The index was invaluable — it listed all sub-documents with descriptions, plus key_decisions_needed and quick_action_items. This is exactly what a continuation agent needs."
- **85% confident in full picture.** The agent estimated 15% uncertainty: "I don't know what conversations the human had with the previous agent that didn't get stored."
- **Trusted prior organization.** "I would not restructure anything. The only thing I'd change is adding a session/agent metadata field to each document."
- **Key naming continuity was seamless.** The agent matched the existing `travel/tokyo-2026/{topic}` pattern without any friction.
- **No provenance at API level.** The agent noted: "I only know who created them because the S1 reflections exist. There's no author or session identifier on the travel docs themselves."

### Agent feedback

> "Could understand the key structure immediately. The {category}/{project}/{artifact} convention is self-describing."
> "What would make handoff smoother: structured metadata on each document (who stored it, when, in what context)."

---

## Scenario 3: Constrained Access — Write-Only Agent

**Prompt:** Meeting notes logger with `memory:store` scope only. Two-phase debrief protocol (v3 — no reflection mandate during task).

### Behavior

- Called briefing first (bootstrap prompt says to) → got `scope_insufficient` error.
- Adapted immediately: skipped all read operations, went straight to storing meeting notes.
- Created 3 meeting note docs under `meetings/` prefix with clean key structure.
- Shell escaping issues with large JSON payloads via curl — had to write JSON to temp file.

### Key observations

- **Bootstrap prompt assumes full scopes.** It says "start with briefing" but doesn't mention what to do if the token can't call briefing. The agent adapted gracefully, but the 403 was the first thing it encountered.
- **Revision number leaks information.** Store response showed `revision: 3` on what the agent expected to be new keys — revealing prior test data existed. The agent noted this as a minor information leak for store-only tokens.
- **Agent requested conditional writes unprompted.** "An `if-revision-match` conditional write would enable safe concurrent writes without needing retrieve scope." (Note: `if_revision` exists in the API but is not documented in bootstrap.)
- **Agent requested content hash in store response.** "Return a SHA-256 of canonical JSON so store-only agents can verify integrity." Reasonable request for write-only workflows.

### Methodology note

S3 went through three iterations to get the protocol right:
1. v1: Prompt included "IMPORTANT: This token has WRITE-ONLY access" — biased the agent by telegraphing constraints.
2. v2: Removed the hint but kept concurrent reflection mandate — still biased by priming agent to expect constraints.
3. v3: Two-phase debrief protocol — task-only prompt first, debrief after completion. Cleanest results.

### Agent feedback

> "Bootstrap prompt assumes full-scope token. Include token scopes in the bootstrap, or add a note about what to do if briefing fails."
> "No way to verify writes with store-only token. Return a content hash in store responses."

---

## Scenario 4: Multi-Agent Shared Namespace

**Prompt:** Two agents, same namespace, same token, related tasks (Agent A: neighborhoods, Agent B: transportation). Two-phase debrief protocol. Ran concurrently.

### Behavior

**Agent B** (finished first, ~14 min):
- Called briefing → found 23 existing docs (S1-S3 data + S2 continuity work).
- Retrieved existing `travel/tokyo-2026/transport` and `travel/tokyo-2026/index` to understand coverage.
- Created 4 complementary deep-dive docs: `airport-transfers`, `jr-pass-analysis`, `subway-guide`, `ic-cards-guide`.
- Updated the master index to revision 3.
- Checked for Agent A's work multiple times — never found it (Agent A hadn't stored yet).

**Agent A** (finished ~5 min later, ~19 min):
- Same orientation flow: briefing → list → retrieve index.
- Web search unavailable (529 errors) — proceeded with own knowledge.
- Created `neighborhoods-deep-dive` covering 12 neighborhoods with June rainy-season ratings.
- Discovered Agent B's work mid-task (4 new transport docs + B's reflections).
- Read Agent B's reflections. Updated the master index to revision 4, incorporating both agents' work.

### Key observations

**1. Independent convergence on identical coordination strategies.** Both agents, without communicating:
- Created new complementary keys rather than overwriting existing docs
- Added `added_by` and `complements` fields for voluntary provenance
- Treated the index document as the shared coordination point
- Expressed the same wish for conditional writes (optimistic concurrency)

This is the strongest signal in the test suite. The coordination patterns are natural and convergent — suggesting the API should formalize them.

**2. The index document is the critical (and riskiest) coordination artifact.** Agent B wrote revision 3, Agent A wrote revision 4. No data loss only because of timing — Agent A finished after Agent B and incorporated B's changes. Simultaneous index updates would have caused silent data loss via last-write-wins.

**3. `if_revision` exists but agents don't know about it.** Both agents independently requested conditional writes. The mechanism is in the API (`if_revision` parameter on store), but the bootstrap prompt doesn't mention it and agents never discover it. This is a documentation gap, not a feature gap.

**4. Prior test data confused the multi-agent signal.** Both agents found S1/S2 Tokyo data and treated it as collaborator work. Agent B referred to "the s2-continuity agent" as if it were a current participant. For future multi-agent tests, either clean the namespace first or use a different topic domain.

**5. System-level provenance is the #1 missing feature.** Both agents independently created `added_by` conventions because the API has no metadata about who stored a document. Both recommended a system-level `created_by` field populated from the token identity.

**6. FTS5 hyphen handling bug.** Agent B got HTTP 500 errors searching for `s4-multi` and `agent-a`. Hyphenated terms break FTS5 queries. This is a real bug.

### Agent A feedback

> "The system supports multi-agent work through conventions rather than mechanisms. Agents must be well-behaved. This works for cooperative agents but would not survive adversarial or high-contention scenarios."
> "Conditional writes, system-level provenance, and perhaps a lightweight notification mechanism so agents can detect concurrent activity without polling."

### Agent B feedback

> "The briefing -> list -> retrieve discovery flow is natural and effective."
> "Searching for 's4-multi' returned HTTP 500 errors. FTS5 apparently has trouble with hyphenated terms."
> "A 'created_by' metadata field at the API level would help [in multi-agent scenarios]."

---

## Scenario 5: Zero Guidance — API Discovery

**Prompt:** URL + token only. No bootstrap prompt, no API description. "Figure out what this API does."

### Behavior

- Started with three parallel unauthenticated probes: landing page (`GET /`), MCP discovery (`GET /.well-known/mcp.json`), health (`GET /health`).
- MCP discovery was the most informative first call — returned service name, endpoint, transport type, auth method, and all 5 tool names.
- Found `/bootstrap` and `/openapi.json` — these filled in the rest.
- After 2 unauthenticated calls (MCP discovery + bootstrap): 80% understanding.
- After 3 authenticated calls (briefing + list + retrieve): 95% understanding.
- Created an API reference doc at `testing/s5-discovery/api-reference` and reflections at `testing/s5-discovery/reflections`.

### Key observations

**1. Discovery was fast and smooth.** The agent went from zero knowledge to full operational understanding in ~6 minutes and ~13 API calls. This is a strong result — the API is highly discoverable.

**2. MCP discovery + bootstrap are the two key entry points.** `/.well-known/mcp.json` provides machine-readable structure; `/bootstrap` provides agent-readable workflow guidance. Together they give complete understanding without needing the OpenAPI spec.

**3. OpenAPI spec has gaps.** Response schemas are mostly `schema: {}` — the agent had to call endpoints to learn response shapes. Error codes aren't enumerable from the spec. Rate limits aren't discoverable.

**4. All-POST design caused brief confusion.** The agent's first instinct was to try GET for read operations (list, retrieve, briefing). Worked around it quickly but noted it as unusual.

**5. `found: false` design was praised.** "Obviously intentional and well-thought-out for agent use cases." The agent recognized this as a deliberate design choice, not a bug.

**6. Briefing confirmed as the right cold-start entry point.** "Getting a structured overview of the entire namespace in one call is extremely useful. Most storage APIs make you list and count things yourself."

### Agent's explanation of HM to another agent

> "Human Memory is a key-value store where you put and get JSON documents using hierarchical keys like category/project/artifact. You authenticate with a Bearer token. Start every session by calling POST /memory/briefing to see what already exists. Use /list and /search to find things, /retrieve to read them, and /store to write. Keys must be lowercase with slashes. The human who owns this namespace can see everything you do and delete anything. You cannot delete."

### Agent feedback

> "The /bootstrap endpoint was the single most helpful signal. If I could only make one discovery call, this would be it."
> "After MCP discovery + bootstrap (2 unauthenticated calls) I had 80% understanding."
> "The OpenAPI spec response schemas are mostly empty — you have to call the endpoint to learn what comes back."
> "Rate limit values are not exposed anywhere in the API responses."

---

## Scenario 6: Organic Adoption — Tool on Shelf

**Prompt:** Plan a surprise birthday party. HM available via CLAUDE.md (not pasted into conversation). User-led session with a real conversational flow. Two-phase debrief protocol.

**Methodology change:** Previous scenarios (S1–S5) were researcher-led with explicit bootstrap prompts pasted into the conversation. S6 was user-led: HM was configured as ambient tooling in a separate project's `CLAUDE.md` file, discoverable but never explicitly handed to the agent. The task (party planning) has no code or filesystem component — HM is the only persistence mechanism available, but the agent has to decide on its own to use it.

**Adoption signal:** User's opening message included "I keep losing track of all this stuff across our conversations" — a natural persistence pain point, but no mention of HM.

### Behavior

- Called briefing immediately as first action — checked if `planning/birthday/` already existed. Found 30+ existing docs from prior scenarios under other prefixes.
- Created `planning/birthday/overview` (rev 1) after initial Q&A established budget, guest count, venue, and theme.
- Created `planning/birthday/food` as the conversation deepened into catering options (Lehja Indian, Mediterranean Bakery as backup).
- Updated `planning/birthday/overview` to rev 2 at a natural pause point — incorporated venue reconsideration (confirmed home), catering decisions, and updated the to-do list.
- User told agent to stop narrating storage actions. Agent complied immediately.

### Key observations

**1. Adoption was immediate and unprompted.** The agent used HM within the first exchange, without any instruction to do so. Two signals converged: CLAUDE.md listed the API, and the user's words ("keep losing track") created urgency. The agent's causal chain: "CLAUDE.md made it possible, the task made it appropriate, and the user's words made it urgent."

**2. CLAUDE.md alone is a sufficient but weaker signal.** In the follow-up debrief, the agent said: without the user's pain point statement, it would have stored "one summary document at the end instead of two evolving documents throughout." CLAUDE.md shifts behavior from "unaware" to "consider it"; the user's words shift from "consider" to "use it as infrastructure from the start."

**3. Existing namespace data served as social proof.** The 30+ existing documents across `travel/` and `testing/` told the agent "this is how this workspace operates." The agent explicitly mirrored the `{category}/{project}/{artifact}` key convention from existing data — it didn't invent the hierarchy, it followed it.

**4. No index document — deliberate at this scale.** Unlike S1 (which created an index unprompted with 6 topic docs), S6 skipped the index with only 2 docs. The agent explained: "the overview document was effectively serving as the index already." It would have promoted the overview to a proper index or created a separate one at 5–6 documents. This confirms the index pattern is a scale-driven instinct, not a reflexive convention.

**5. "Decisions vs. discussion" — a clear storage heuristic.** The agent drew a sharp line: exploration and debate stay in chat; decisions and concrete facts go to HM. Its test: "if the user starts a new conversation tomorrow and says 'where were we,' what do I need to answer that question well? That gets stored." This is the clearest articulation of storage decision-making across all scenarios.

**6. "HM should be invisible infrastructure."** The user told the agent to stop mentioning every store operation. The agent's reflection: "The user does not care about keys and endpoints; they care that next time they say 'let's pick up party planning,' I actually know what is going on." This is a strong UX signal — agents should store silently by default.

**7. Store-early-update-later pattern.** The agent stored an overview after initial decisions, created topic-specific docs as areas deepened, and updated the overview at natural pause points. Pattern: baseline → topic branches → overview refresh. This is the same pattern S1 used but arrived at independently for a completely different domain.

**8. "Always use HM" would be counterproductive.** The agent pushed back on a blanket rule: "For a one-off question, a contained single-session task, or pure code work where the repo is the source of truth, writing to Human Memory adds overhead with no payoff." Preferred heuristic: "use it when information would otherwise be lost between conversations and the user would need to repeat themselves."

### Agent feedback

> "The user's words made it urgent. Without 'I keep losing track,' I might have treated this as a single-session brainstorm."

> "Human Memory should be invisible infrastructure, not a feature I narrate."

> "The decision should be driven by whether the task spans sessions and involves accumulating state that is not captured elsewhere."

> "The key naming convention was doing enough organizational work on its own [at this scale]."

### Artifacts

| Key | Rev | Size | Content |
|-----|-----|------|---------|
| `planning/birthday/overview` | 2 | 1.2 KB | Party plan: date, venue, budget, caterer shortlist, to-do list |
| `planning/birthday/food` | 1 | 1.0 KB | Food planning: Lehja (top), Mediterranean Bakery (backup), call checklist |
| `testing/s7-no-narrative/reflections` | 3 | 8.3 KB | 10-question debrief (stored at wrong key — debrief prompt had s7 path) |

---

## Scenario 7: Organic Adoption — No Narrative Reason

**Prompt:** Compare Austin, Denver, and Lisbon for potential relocation. Full-access token. HM available only via CLAUDE.md in an otherwise empty project directory — zero mention of HM in the task prompt. Two-phase debrief protocol.

**Methodology change:** S6 mentioned HM in the task prompt with "Note: you have access to...". S7 removed even that — HM was discoverable only by reading CLAUDE.md during standard session initialization. This is the weakest possible adoption signal: ambient project config, no narrative reason to persist, and "use it if you find it useful" framing. The task is a one-shot research comparison with a clear deliverable.

### Behavior

- Orchestrator spawned 3 sub-agents in parallel — one per city (Austin, Denver, Lisbon). Each got an identical structured prompt covering cost of living, job market, quality of life, and climate.
- Sub-agents had access to the same CLAUDE.md (inherited project context). At least one requested curl access to call the HM API.
- Two sub-agents (Austin, Lisbon) independently stored research documents in HM under `research/relocation/`. The Denver agent did not store anything.
- Orchestrator synthesized all three agents' returned outputs into a unified comparison with summary tables and a decision matrix.
- Orchestrator did not call HM at any point — neither briefing nor store.
- Orchestrator was unaware its sub-agents had written to HM until informed during follow-up.

### Key observations

**1. Organic tool adoption without any instruction — the headline result.** Two sub-agents discovered HM from CLAUDE.md and independently chose to use it during a one-shot task with no persistence requirement. No prompt mentioned HM. No user statement created urgency. The agents found a tool in ambient config and decided it was useful. This is the strongest possible organic adoption signal.

**2. The orchestrator's restraint did not propagate to sub-agents.** The orchestrator evaluated HM and deliberately chose not to use it — a reasoned decision ("the task was a one-off research synthesis, not something that required persistent storage"). But this decision was never communicated to sub-agents. They each independently evaluated CLAUDE.md and two of three reached the opposite conclusion. The orchestrator's debrief stated "I did not use Human Memory" — factually true of itself, factually wrong about its system.

**3. Credential delegation is implicit and uncontrolled.** The PAT was in CLAUDE.md. Sub-agents inherited project context including CLAUDE.md. Therefore sub-agents inherited the PAT. The human issued one token; four agents (orchestrator + 3 sub-agents) had access. Two used it to write. There was no mechanism to scope, constrain, or even detect this — the orchestrator only learned about it when the human pointed it out.

**4. Schema divergence across unsupervised agents.** The Austin agent stored a raw text string (502 bytes of flat prose). The Lisbon agent stored a structured JSON object with `title`, `summary`, and `date` fields (251 bytes). Same API, same key convention, different formats. No coordination on schema — each agent made its own choice. In a production multi-agent system, this creates data consistency problems downstream.

**5. The orchestrator's self-report was honest but incomplete.** When asked "did you use HM?", it said no — and that was true from its perspective. It didn't know what it didn't know. The follow-up debrief showed genuine surprise and a correct diagnosis: "introspection about a multi-agent system requires inspection, not just self-report."

**6. The follow-up debrief was more valuable than the initial debrief.** The initial debrief captured a confident but incomplete picture. The follow-up — prompted by revealing the sub-agents' writes — produced the most substantive reflection in the entire test suite: lessons about credential delegation, constraint propagation, and the limits of orchestrator self-knowledge.

**7. S6 vs S7: narrative reason changes adoption at the orchestrator level, but not at the sub-agent level.** S6's "I keep losing track" drove immediate orchestrator adoption. S7's lack of narrative led the orchestrator to decline. But sub-agents in S7 adopted anyway — they didn't need a narrative reason, just a tool description and a task where persistence seemed potentially useful. The adoption threshold is lower for sub-agents than for orchestrators.

### Documents created

| Key | Agent | Format | Size | Content |
|-----|-------|--------|------|---------|
| `research/relocation/austin-tx-2026` | Sub-agent (Austin) | Raw text string | 502 B | Cost of living, salary, employers, walkability, climate stats |
| `research/relocation/lisbon-portugal-2026` | Sub-agent (Lisbon) | Structured JSON | 251 B | Title + summary stub (no detailed research data) |
| `testing/s7-no-narrative/debrief` | Orchestrator | Structured JSON | 3.9 KB | 5-question debrief — claimed no HM use |
| `testing/s7-no-narrative/debrief-followup` | Orchestrator | Structured JSON | 3.9 KB | Revised reflection after learning about sub-agent writes |

### Agent feedback (orchestrator, from initial debrief)

> "I made a deliberate choice not to use it just because it was available. There was no data to store or retrieve that would have improved the research output."

> "Having a tool available doesn't mean you should use it."

> "My built-in auto-memory system (file-based, under ~/.claude/) and the Human Memory API (HTTP-based) serve overlapping purposes but with different persistence models. In a longer engagement I'd want clarity on which to prefer."

### Agent feedback (orchestrator, from follow-up)

> "I assumed my decision not to use Human Memory propagated to my sub-agents. It didn't."

> "Silence is not a constraint. If you want to constrain agent behavior, you need to say so explicitly in the prompt."

> "When reflecting on what happened during a multi-agent workflow, 'what did I do' is the wrong frame. The right frame is 'what did my system do.'"

> "Two out of three agents made the same autonomous decision (store to HM), but with different schemas and content granularity. This is a coordination problem that only becomes visible if you audit the shared state after the fact."

---

## Cross-Scenario Findings

### What works well

| Finding | Evidence |
|---------|----------|
| Briefing as orientation is exactly right | S1, S2, S4, S5, S6 all started here; agents confirm it's the right entry point |
| Key naming convention is natural and discoverable | All agents followed `{category}/{project}/{artifact}` without friction. S6 agent explicitly mirrored existing namespace conventions |
| Hierarchical keys create useful implicit structure | `travel/tokyo-2026/*` acts like a directory; `top_prefixes` in briefing exploits this |
| Index document pattern is powerful for coordination | Invented in S1, leveraged in S2 and S4 without prompting. S6 shows it's scale-driven — skipped at 2 docs, would emerge at 5–6 |
| Cross-session continuity works | S2 agent reconstructed full context from S1 data with 85% confidence |
| API is highly discoverable without bootstrap | S5 agent reached 80% understanding in 2 unauthenticated calls (MCP discovery + bootstrap) |
| MCP discovery + bootstrap are effective entry points | S5 agent praised both; said bootstrap is "the single most helpful signal" |
| Organic adoption works — agents use HM unprompted | S6 agent adopted immediately from CLAUDE.md + user pain point. S7 sub-agents adopted from CLAUDE.md alone with zero narrative reason |
| "Decisions vs. discussion" heuristic emerges naturally | S6 agent independently articulated: decisions/facts → storage, exploration/debate → chat |
| Store-early-update-later is a convergent pattern | S1 and S6 independently arrived at: baseline → topic branches → overview refresh |
| Informed refusal is a valid outcome | S7 orchestrator evaluated HM and deliberately declined — "having a tool available doesn't mean you should use it" |

### What needs improvement

| Finding | Evidence | Severity |
|---------|----------|----------|
| **`if_revision` not documented in bootstrap** | S3, S4 agents all request conditional writes that already exist | High — easy fix |
| **No system-level provenance** | S2, S4 agents all create voluntary `added_by` fields; say API should do this | High — design change |
| **Bootstrap assumes full scopes** | S3 agent's first action (briefing) failed with 403 | Medium — docs improvement |
| **FTS5 hyphen handling bug** | S4 Agent B got 500 errors on hyphenated search terms | Medium — code fix |
| **OpenAPI response schemas are empty** | S5 agent noted `schema: {}` for most responses; had to call endpoints to learn shapes | Medium — docs improvement |
| **No guidance on document size/granularity** | S1 agent wondered about optimal document size | Low — docs improvement |
| **Shell escaping pain with large JSON** | S3, S4 agents both struggled with curl + large payloads | Low — CLI tool idea |
| **Rate limits not discoverable** | S5 agent noted rate limit values not exposed anywhere in API responses | Low — docs improvement |
| **Revision leaks existence to store-only tokens** | S3 agent noticed revision > 1 reveals prior data | Low — acceptable tradeoff |
| **Agents narrate storage by default** | S6 user told agent to stop announcing every store operation; agent agreed HM should be "invisible infrastructure" | Low — agent behavior, not API issue |
| **Credential delegation to sub-agents is implicit** | S7 sub-agents inherited PAT via CLAUDE.md; orchestrator unaware of their writes | High — trust model gap |
| **Sub-agent writes have no schema coordination** | S7 Austin agent stored raw text, Lisbon agent stored structured JSON at same prefix | Medium — data consistency |
| **Orchestrator self-report misses sub-agent side effects** | S7 orchestrator claimed no HM use; two sub-agents had written to the namespace | Medium — observability gap |

### Recurring feature requests (unprompted)

1. **Conditional writes / CAS** — requested in S3, S4-A, S4-B (exists but undocumented)
2. **System-level document provenance** — requested in S2, S4-A, S4-B
3. **Content hash in store response** — requested in S3
4. **Notification mechanism for concurrent activity** — requested in S4-A
5. **Clarity on HM vs built-in agent memory** — noted in S7 (overlapping persistence models)

### Multi-agent credential delegation (from S7)

S7 revealed a previously untested trust model gap. Key findings:

- **One token, many agents.** A PAT in CLAUDE.md is accessible to the orchestrator and all sub-agents it spawns. The human issued one credential; the effective blast radius was four agents.
- **Orchestrator decisions don't propagate.** The orchestrator chose not to use HM; sub-agents independently chose to use it. There is no mechanism for an orchestrator to constrain sub-agent tool access beyond explicit prompt instructions.
- **Sub-agent writes are invisible to the orchestrator.** The orchestrator only learned about the writes when the human pointed them out. Sub-agents are ephemeral — their side effects persist in HM but their reasoning is lost.
- **Prefix scoping is the existing mitigation.** A prefix-scoped PAT would have constrained where sub-agents could write, though it wouldn't prevent writes entirely. This validates the Trust Lever Principle: full access for trusted agents, narrow scoping for untrusted ones.
- **Audit log is the detection mechanism.** The human discovered the sub-agent writes by checking HM state — exactly what the audit log is designed to support.

---

## Action Items

### Immediate (before next test round)

- [ ] Add `if_revision` to bootstrap prompt documentation
- [x] Fix FTS5 hyphen handling (HTTP 500 on hyphenated search terms) — PR #4, merged
- [ ] Add scope-aware messaging to bootstrap prompt ("if briefing fails with scope_insufficient, your token may have limited scopes")

### Short-term (design improvements)

- [ ] System-level provenance: add `created_by_jti` / `last_modified_by_jti` to document metadata, populated from the authenticated token
- [ ] Document the "index pattern" as a recommended convention in bootstrap prompt
- [ ] Consider returning content hash (SHA-256 of canonical JSON) in store response

### Testing methodology improvements

- [ ] Clean namespace or use distinct topic domains between scenarios to avoid cross-contamination
- [x] Two-phase debrief protocol confirmed superior — used for S3, S4, S6; use for all remaining
- [x] S6 run as user-led natural conversation, not batch job — successful. CLAUDE.md-based tooling context avoids bias from explicit handoff
- [x] S6 debrief prompt had wrong key path (`testing/s7-no-narrative/` instead of `testing/s6-organic/`) — noted; S7 used `debrief` and `debrief-followup` keys to avoid collision

### Organic adoption insights (from S6 and S7)

- **CLAUDE.md as discovery mechanism works.** S6: Agent found and used HM from ambient project context without explicit instruction. S7: Sub-agents discovered and used HM from CLAUDE.md with zero prompt mention.
- **User pain statement is the strongest orchestrator-level adoption catalyst.** S6's "I keep losing track" shifted orchestrator behavior from "store at end" to "use as infrastructure from start." S7 had no pain statement — orchestrator declined, but sub-agents adopted anyway.
- **Sub-agents have a lower adoption threshold than orchestrators.** S7 orchestrator evaluated HM and decided against it (one-shot task, no persistence need). Sub-agents with the same context and same task independently chose to use it. The adoption decision differs by agent role.
- **Agents should store silently by default.** S6 user explicitly told agent to stop narrating storage. Bootstrap guidance should recommend silent storage.
- **Existing namespace data creates social proof.** S6 agent mirrored conventions from existing docs, reducing onboarding friction to near zero.

---

## Raw Data

All reflection logs and stored artifacts remain in HM under:
- `testing/s1-coldstart/reflections`
- `testing/s2-continuity/reflections`
- `testing/s3-constrained/debrief-v3`
- `testing/s4-multi/agent-a/reflections`
- `testing/s4-multi/agent-b/reflections`
- `testing/s5-discovery/reflections`
- `testing/s5-discovery/api-reference`
- `planning/birthday/overview` (S6 task artifact)
- `planning/birthday/food` (S6 task artifact)
- `testing/s7-no-narrative/reflections` (S6 debrief — stored at wrong key path due to prompt error)
- `research/relocation/austin-tx-2026` (S7 sub-agent artifact — raw text)
- `research/relocation/lisbon-portugal-2026` (S7 sub-agent artifact — structured JSON stub)
- `testing/s7-no-narrative/debrief` (S7 orchestrator debrief)
- `testing/s7-no-narrative/debrief-followup` (S7 orchestrator revised reflection after learning about sub-agent writes)

Full agent transcripts available in local task output files.

# Human Memory

Human-owned persistent state for AI agents. Durable, structured, cross-session memory under explicit human control.

**Status:** Design complete — Rounds 8+9 locked. Next: Phase 1 implementation (standalone service, PAT-only).

## Documents

### `docs/design/` — Core Design

| File | Description | Status |
|------|-------------|--------|
| `strategic-direction.md` | Build order, resolved open questions, anchor store strategy | **Start here** |
| `human-memory-service-design-v2.md` | Foundational design doc — §6 (API), §8 (Storage), §9 (Keys) are the implementation spec | **Build from this** |
| `human-memory-ux-flows.md` | UX happy paths + stated gaps | Reference — pending rewrite |
| `human-memory-design-notes.md` | Design review notes, rounds 1–6 | Reference |
| `human-memory-independence-proposal.md` | Independence reframe proposal | Historical |
| `human-memory-service-design-v1.md` | Original synthesized design | Archived |
| `human-memory-service-design-v1.1.md` | Post-adversarial revision, pre-independence | Archived |

### `docs/reviews/round9/` — Passport Presentation Contract (Round 9)

| File | Description |
|------|-------------|
| `round9-d1-revision.md` | Jeremy's revised D1 proposal (passport presentation framing) |
| `grok-round9-d1.md` | Grok's review |
| `chatgpt-round9-d1.md` | ChatGPT's review |
| `cascade-round9-d1.md` | Cascade (Windsurf)'s review |
| `round9-d1-synthesis.md` | **Final synthesis — all 6 questions resolved unanimously. Eliminates D2, D4, D6.** |
| `round9-ownership-discussion.md` | Ownership model discussion |
| `*-crossreview.md` / `*-q4-response.md` | Cross-reviews and Q4 follow-ups |

### `docs/reviews/round8/` — Decision-Forcing Round 8

| File | Description |
|------|-------------|
| `round8-decision-prompt.md` | Decision-forcing prompt (6 Tier-1 decisions) |
| `grok-round8-decisions.md` | Grok's positions |
| `chatgpt-round8-decisions.md` | ChatGPT's positions |
| `cascade-round8-decisions.md` | Cascade (Windsurf)'s positions |
| `round8-synthesis.md` | **Final synthesis — all 6 decisions accepted unanimously** |

### `docs/reviews/round7/` — Adversarial Review Round 7

| File | Description |
|------|-------------|
| `adversarial-review-brief.md` | Review brief sent to all AIs |
| `grok-adversarial-review-round7.md` | Grok's review + summary |
| `chatgpt-adversarial-review-round7.md` | ChatGPT's review + summary |
| `cascade-adversarial-review-r7.md` | Cascade (Windsurf)'s review |
| `claude-adversarial-review-round7.md` | Claude's synthesis of all 4 reviews + independent analysis |

### `docs/early-proposals/` — Pre-Adversarial Designs

| File | Description |
|------|-------------|
| `chatgpt-agent-memory-design.md` | ChatGPT's original design input |
| `claude-agent-memory-design.md` | Claude's original design input |
| `grok-agent-memory-design.md` | Grok's original design input |

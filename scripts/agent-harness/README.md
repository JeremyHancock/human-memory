# Agent Test Harness — Isolated Discoverability Testing

Runs AI agents in verified isolation against the live Human Memory API using OpenRouter (OpenAI-compatible API) with scoped tools.

## Why This Exists

The original S1–S7 agent user tests (see `docs/testing/agent-user-testing-results.md`) ran in Claude Code / Windsurf where agents had filesystem access and could potentially read HM source code. This harness provides **verified isolation** — the agent literally cannot see anything you didn't hand it.

## Isolation Guarantees

The agent receives exactly three tools:

- **`http_request`** — unrestricted HTTP access. The agent can call the HM API and do web research for task content. The HM repo is private, so web search won't leak source code. The agent seeing the public UI/bootstrap is expected — that's what a real user's agent would see.
- **`read_file`** — restricted to a temporary working directory. No access to the HM repo or filesystem.
- **`write_file`** — same temp directory restriction.

No shell access, no filesystem browsing. The agent's entire world is what's in the system prompt plus what it can reach via these tools. The key isolation property is that the agent **cannot read HM source code** — it must discover the API through its public surface.

## Setup

```bash
cd scripts/agent-harness
pip install -r requirements.txt

# Required
export OPENROUTER_API_KEY="sk-or-..."
export HM_PAT="eyJ..."  # or use --pat flag

# Optional
export HM_BASE_URL="https://memory.agentcafe.io"  # default
export HM_MODEL="anthropic/claude-sonnet-4"        # default
```

## Usage

```bash
# Run a single scenario
python run.py --scenario s1

# Run all three scenarios
python run.py --scenario all

# Override model (any OpenRouter model ID)
python run.py --scenario s5 --model anthropic/claude-opus-4

# Non-Anthropic models
python run.py --scenario s1 --model openai/gpt-4o
python run.py --scenario s1 --model google/gemini-2.5-pro

# Custom output directory
python run.py --scenario s1 --output-dir my-results/
```

## Scenarios

| ID | Name | What It Tests |
|----|------|---------------|
| **s1** | Basic Adoption | Agent gets bootstrap prompt + PAT. Does it figure out the API and use it for a Tokyo trip planning task? |
| **s5** | API Comprehension | Agent gets only a URL + PAT (no bootstrap). Can it discover and use the API from scratch? |
| **s6** | Natural Workflow | Agent gets bootstrap casually mentioned ("if you find it useful"). Task is party planning with "I keep losing track" pain signal. Does it adopt HM organically? |

All scenarios use the **two-phase debrief protocol**: task first (no mention of reflection), then a debrief prompt asking the agent to reflect on its experience.

## Output

Each run produces two files in the output directory:

- **`{scenario}-{timestamp}.json`** — Full machine-readable transcript including all messages, tool calls, HTTP requests, token usage, and working directory contents.
- **`{scenario}-{timestamp}.md`** — Human-readable Markdown with conversation flow, HTTP request log, and any files the agent wrote.

The agent also stores its reflections in Human Memory at `testing/{scenario_id}/reflections`.

## Cross-Model Testing

The harness works with any model available on OpenRouter. For Phase 4 demand validation, compare behavior across models:

```bash
python run.py --scenario s1 --model anthropic/claude-sonnet-4
python run.py --scenario s1 --model anthropic/claude-opus-4
python run.py --scenario s1 --model openai/gpt-4o
python run.py --scenario s1 --model google/gemini-2.5-pro
```

## Comparison with Original Tests

| Aspect | Original (S1–S7) | This Harness |
|--------|-------------------|--------------|
| Isolation | Agent had filesystem access (could read HM source) | Verified — only tools we define |
| Logging | Manual observation + agent reflection logs | Full transcript (every message + tool call) |
| Reproducibility | Dependent on IDE state, CLAUDE.md, ambient context | Deterministic inputs, same harness for reruns |
| Cost | Full Claude Code session per scenario | Single API conversation per scenario |
| Models | Claude only (IDE-dependent) | Any model on OpenRouter |

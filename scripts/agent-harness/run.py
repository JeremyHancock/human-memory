#!/usr/bin/env python3
"""CLI runner for isolated agent test harness.

Usage:
    python run.py --scenario s1 --pat <token>
    python run.py --scenario s5 --pat <token>
    python run.py --scenario s6 --pat <token>
    python run.py --scenario all --pat <token>

Environment variables:
    OPENROUTER_API_KEY  Required for OpenRouter API access
    HM_PAT              Alternative to --pat flag
    HM_BASE_URL         Override default (https://memory.agentcafe.io)
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from harness import AgentHarness
from scenarios import s1_basic_adoption, s5_api_comprehension, s6_natural_workflow

SCENARIOS = {
    "s1": ("s1_basic_adoption", s1_basic_adoption),
    "s5": ("s5_api_comprehension", s5_api_comprehension),
    "s6": ("s6_natural_workflow", s6_natural_workflow),
}


def run_scenario(
    name: str, scenario_fn, *, pat: str, base_url: str, model: str, api_key: str, output_dir: Path
) -> dict:
    """Run a single scenario and save results."""
    print(f"\n{'=' * 60}")
    print(f"  Scenario: {name}")
    print(f"  Model:    {model}")
    print(f"  Target:   {base_url}")
    print(f"{'=' * 60}\n")

    harness = AgentHarness(
        api_key=api_key,
        model=model,
        hm_base_url=base_url,
        pat=pat,
    )

    # Fetch bootstrap for scenarios that need it
    bootstrap = None
    if name in ("s1", "s6"):
        print("Fetching bootstrap from API...")
        bootstrap = harness.fetch_bootstrap()
        print(f"  Got {len(bootstrap['endpoints'])} endpoint schemas\n")

    # Build scenario config
    if name == "s5":
        config = scenario_fn(pat=pat, base_url=base_url)
    else:
        config = scenario_fn(pat=pat, bootstrap=bootstrap)

    print(f"Description: {config['description']}")
    print(f"Work dir:    {harness.work_dir}")
    print(f"Max turns:   {harness.max_task_turns} task + {harness.max_debrief_turns} debrief")
    print()

    # Run the session
    result = harness.run(
        system_prompt=config["system_prompt"],
        user_message=config["user_message"],
        debrief_prompt=config.get("debrief_prompt"),
        scenario_id=config["scenario_id"],
    )

    # Add description to result
    result["description"] = config["description"]

    # Save outputs
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    base_name = f"{config['scenario_id']}-{timestamp}"

    json_path = output_dir / f"{base_name}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, default=str)

    md_path = output_dir / f"{base_name}.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(format_markdown(result))

    # Print summary
    print(f"\n{'—' * 40}")
    print(f"  Elapsed:       {result['elapsed_seconds']}s")
    print(f"  Input tokens:  {result['total_input_tokens']:,}")
    print(f"  Output tokens: {result['total_output_tokens']:,}")
    print(f"  Tool calls:    {result['tool_calls']}")
    print(f"  HTTP requests: {len(result['http_requests'])}")
    print(f"  Work files:    {list(result['work_dir_files'].keys()) or '(none)'}")
    print(f"  JSON:          {json_path}")
    print(f"  Markdown:      {md_path}")
    print(f"{'—' * 40}")

    harness.cleanup()
    return result


def format_markdown(result: dict) -> str:
    """Format results as a human-readable Markdown document."""
    lines = [
        f"# {result['scenario_id']}",
        "",
        f"**Description:** {result.get('description', '')}",
        f"**Model:** {result['model']}  ",
        f"**Elapsed:** {result['elapsed_seconds']}s  ",
        f"**Tokens:** {result['total_input_tokens']:,} input / "
        f"{result['total_output_tokens']:,} output  ",
        f"**Tool calls:** {result['tool_calls']}  ",
        f"**HTTP requests:** {len(result['http_requests'])}",
        "",
        "---",
        "",
        "## HTTP Request Log",
        "",
        "| # | Method | Path | Status |",
        "|---|--------|------|--------|",
    ]

    base = result.get("hm_base_url", "")
    for i, req in enumerate(result["http_requests"], 1):
        path = req["url"]
        if base:
            path = path.replace(base, "")
        lines.append(f"| {i} | {req['method']} | `{path}` | {req['status']} |")

    lines.extend(["", "---", "", "## Conversation", ""])

    for event in result["transcript"]:
        etype = event.get("event", "")

        if etype == "system_prompt":
            lines.append("### System Prompt")
            lines.append("")
            lines.append("```")
            # Truncate for readability
            content = event.get("content", "")
            if len(content) > 3000:
                content = content[:3000] + "\n... (truncated)"
            lines.append(content)
            lines.append("```")
            lines.append("")

        elif etype == "user_message":
            phase = event.get("phase", "")
            lines.append(f"### User ({phase})")
            lines.append("")
            lines.append(event.get("content", ""))
            lines.append("")

        elif etype == "assistant_message":
            phase = event.get("phase", "")
            usage = event.get("usage", {})
            tokens = f"[{usage.get('input_tokens', '?')}in/{usage.get('output_tokens', '?')}out]"
            lines.append(f"### Assistant ({phase}) {tokens}")
            lines.append("")
            for block in event.get("content", []):
                if block["type"] == "text":
                    lines.append(block["text"])
                    lines.append("")
                elif block["type"] == "tool_use":
                    input_str = json.dumps(block["input"], indent=2)
                    lines.append(f"**Tool call:** `{block['name']}`")
                    lines.append(f"```json\n{input_str}\n```")
                    lines.append("")

        elif etype == "tool_result":
            res = event.get("result", "")
            if isinstance(res, dict):
                res_str = json.dumps(res, indent=2, default=str)
            else:
                res_str = str(res)
            if len(res_str) > 2000:
                res_str = res_str[:2000] + "\n... (truncated)"
            lines.append(f"**Tool result** (`{event.get('tool', '?')}`):")
            lines.append(f"```json\n{res_str}\n```")
            lines.append("")

        elif etype == "warning":
            lines.append(f"**Warning:** {event.get('message', '')}")
            lines.append("")

    # Working directory files
    work_files = result.get("work_dir_files", {})
    if work_files:
        lines.extend(["---", "", "## Working Directory Files", ""])
        for path, content in work_files.items():
            lines.append(f"### `{path}`")
            lines.append("")
            if len(content) > 5000:
                content = content[:5000] + "\n... (truncated)"
            lines.append(f"```\n{content}\n```")
            lines.append("")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Isolated agent test harness for Human Memory",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--scenario",
        choices=["s1", "s5", "s6", "all"],
        required=True,
        help="Which scenario to run (s1/s5/s6/all)",
    )
    parser.add_argument(
        "--pat",
        default=os.environ.get("HM_PAT"),
        help="Human Memory PAT (or set HM_PAT env var)",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("HM_BASE_URL", "https://memory.agentcafe.io"),
        help="HM API base URL (default: https://memory.agentcafe.io)",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("HM_MODEL", "anthropic/claude-sonnet-4"),
        help="OpenRouter model ID (default: anthropic/claude-sonnet-4)",
    )
    parser.add_argument(
        "--output-dir",
        default="results",
        help="Directory for output files (default: results/)",
    )
    args = parser.parse_args()

    # Validate
    if not args.pat:
        print("Error: PAT required. Use --pat or set HM_PAT env var.", file=sys.stderr)
        sys.exit(1)

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("Error: OPENROUTER_API_KEY env var required.", file=sys.stderr)
        sys.exit(1)

    output_dir = Path(args.output_dir)
    scenarios_to_run = (
        ["s1", "s5", "s6"] if args.scenario == "all" else [args.scenario]
    )

    results = {}
    for name in scenarios_to_run:
        _, fn = SCENARIOS[name]
        try:
            results[name] = run_scenario(
                name,
                fn,
                pat=args.pat,
                base_url=args.base_url,
                model=args.model,
                api_key=api_key,
                output_dir=output_dir,
            )
        except KeyboardInterrupt:
            print("\nInterrupted.")
            sys.exit(1)
        except Exception as exc:
            print(f"\nError in {name}: {exc}", file=sys.stderr)
            import traceback
            traceback.print_exc()

    # Multi-scenario summary
    if len(results) > 1:
        print(f"\n{'=' * 60}")
        print("  All scenarios complete")
        print(f"{'=' * 60}")
        for name, r in results.items():
            total_tokens = r["total_input_tokens"] + r["total_output_tokens"]
            print(
                f"  {name}: {r['elapsed_seconds']}s, "
                f"{r['tool_calls']} tool calls, "
                f"{total_tokens:,} tokens"
            )


if __name__ == "__main__":
    main()

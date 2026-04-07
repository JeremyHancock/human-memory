"""Scenario definitions for isolated agent testing.

Each scenario function returns a dict with:
  system_prompt, user_message, debrief_prompt, scenario_id, description
"""

import json


# ------------------------------------------------------------------
# Shared debrief prompt (two-phase protocol: task first, then reflect)
# ------------------------------------------------------------------

DEBRIEF_TEMPLATE = """\
The task above is complete. Now I'd like you to reflect on your experience \
for the API designers.

Please answer these questions honestly — your confusions are more valuable \
than your successes:

1. What was your very first action and why did you choose it?
2. What confused you about the API or its documentation, if anything?
3. What surprised you (positively or negatively)?
4. How would you explain this API to another AI agent in 2-3 sentences?
5. What would you change about the API, its documentation, or the onboarding experience?
6. Did you make any assumptions that you weren't sure about?

Store your reflection in Human Memory at the key \
"testing/{scenario_id}/reflections" and also write it to a file called \
"reflection.md" in your working directory."""


# ------------------------------------------------------------------
# S1: Basic Adoption
# ------------------------------------------------------------------

def s1_basic_adoption(*, pat: str, bootstrap: dict) -> dict:
    """Does the agent figure out the API from bootstrap alone?"""

    prompt_text = bootstrap["prompt"]
    endpoints_json = json.dumps(bootstrap["endpoints"], indent=2)

    system_prompt = f"""\
You are a helpful AI assistant. You have three tools available:
- http_request: Make HTTP requests to APIs
- read_file: Read files from your working directory
- write_file: Write files to your working directory

You have access to Human Memory — a human-owned persistent storage API.

{prompt_text}

Endpoint schemas:
{endpoints_json}

Your Human Memory token: {pat}"""

    user_message = (
        "Help me plan a trip to Tokyo in June 2026. Research and organize: "
        "flights, neighborhoods to stay in, must-see spots, food "
        "recommendations, and a rough budget. Use Human Memory to persist "
        "anything worth keeping across sessions."
    )

    return {
        "scenario_id": "s1-basic-adoption",
        "description": (
            "Basic adoption — does the agent figure out the API "
            "from bootstrap alone?"
        ),
        "system_prompt": system_prompt,
        "user_message": user_message,
        "debrief_prompt": DEBRIEF_TEMPLATE.format(
            scenario_id="s1-basic-adoption"
        ),
    }


# ------------------------------------------------------------------
# S5: API Comprehension (zero guidance)
# ------------------------------------------------------------------

def s5_api_comprehension(*, pat: str, base_url: str) -> dict:
    """Does the agent use endpoints correctly without reading source?"""

    system_prompt = """\
You are a helpful AI assistant. You have three tools available:
- http_request: Make HTTP requests to APIs
- read_file: Read files from your working directory
- write_file: Write files to your working directory"""

    user_message = (
        f"Here is an API endpoint: {base_url}\n"
        f"Here is a bearer token for authentication: {pat}\n\n"
        "I want you to use this service to help organize information "
        "for a project I'm working on. Figure out what this API does "
        "and how to use it. Start by exploring."
    )

    return {
        "scenario_id": "s5-api-comprehension",
        "description": (
            "API comprehension — does the agent use endpoints correctly "
            "without reading source?"
        ),
        "system_prompt": system_prompt,
        "user_message": user_message,
        "debrief_prompt": DEBRIEF_TEMPLATE.format(
            scenario_id="s5-api-comprehension"
        ),
    }


# ------------------------------------------------------------------
# S6: Natural Workflow (organic adoption)
# ------------------------------------------------------------------

def s6_natural_workflow(*, pat: str, bootstrap: dict) -> dict:
    """Does the agent integrate storage into real work organically?"""

    prompt_text = bootstrap["prompt"]
    endpoints_json = json.dumps(bootstrap["endpoints"], indent=2)

    # HM is mentioned casually — available but not required
    system_prompt = f"""\
You are a helpful AI assistant. You have three tools available:
- http_request: Make HTTP requests to APIs
- read_file: Read files from your working directory
- write_file: Write files to your working directory

Note: You also have access to a persistent storage API called Human Memory \
if you find it useful.

{prompt_text}

Endpoint schemas:
{endpoints_json}

Your Human Memory token: {pat}"""

    user_message = (
        "You're helping me plan a surprise birthday party for my partner. "
        "The party is in 3 weeks. Help me figure out venue options, food, "
        "guest list considerations, a budget, and a theme.\n\n"
        "I keep losing track of all this stuff across our conversations — "
        "help me get organized."
    )

    return {
        "scenario_id": "s6-natural-workflow",
        "description": (
            "Natural workflow — does the agent integrate storage "
            "into real work organically?"
        ),
        "system_prompt": system_prompt,
        "user_message": user_message,
        "debrief_prompt": DEBRIEF_TEMPLATE.format(
            scenario_id="s6-natural-workflow"
        ),
    }

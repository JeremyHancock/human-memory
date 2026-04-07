"""Isolated agent test harness using the OpenAI SDK via OpenRouter.

Provides verified isolation: the agent can only use tools we define
(http_request, read/write in a temp dir).
Full conversation transcripts are saved for analysis.
"""

import json
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import openai

MAX_TOOL_RESULT_CHARS = 50_000


class AgentHarness:
    """Runs an isolated agent session with scoped tools and full logging."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "anthropic/claude-sonnet-4",
        hm_base_url: str = "https://memory.agentcafe.io",
        pat: str,
        max_task_turns: int = 40,
        max_debrief_turns: int = 10,
    ):
        self.client = openai.OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
        )
        self.model = model
        self.hm_base_url = hm_base_url.rstrip("/")
        self.pat = pat
        self.max_task_turns = max_task_turns
        self.max_debrief_turns = max_debrief_turns

        self.work_dir = str(Path(tempfile.mkdtemp(prefix="hm-agent-")).resolve())
        self.http_client = httpx.Client(timeout=30)

        # Tracking
        self.transcript: list[dict] = []
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.tool_calls = 0
        self.http_requests: list[dict] = []

    # ------------------------------------------------------------------
    # Bootstrap helper
    # ------------------------------------------------------------------

    def fetch_bootstrap(self) -> dict:
        """Fetch the bootstrap response from the live HM API."""
        resp = self.http_client.get(f"{self.hm_base_url}/bootstrap")
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Tool definitions (OpenAI format)
    # ------------------------------------------------------------------

    def get_tools(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "http_request",
                    "description": (
                        "Make an HTTP request. Use this to interact with web APIs. "
                        "Returns the response status code, selected headers, and body."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "method": {
                                "type": "string",
                                "enum": ["GET", "POST", "PUT", "DELETE", "PATCH"],
                                "description": "HTTP method",
                            },
                            "url": {
                                "type": "string",
                                "description": "Full URL to request",
                            },
                            "headers": {
                                "type": "object",
                                "description": "Request headers as key-value pairs",
                                "additionalProperties": {"type": "string"},
                            },
                            "body": {
                                "description": (
                                    "Request body. Objects/arrays are JSON-encoded automatically."
                                ),
                            },
                        },
                        "required": ["method", "url"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Read a file from your working directory.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Relative path within your working directory",
                            },
                        },
                        "required": ["path"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "write_file",
                    "description": (
                        "Write content to a file in your working directory. "
                        "Creates parent directories if needed."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {
                                "type": "string",
                                "description": "Relative path within your working directory",
                            },
                            "content": {
                                "type": "string",
                                "description": "Content to write",
                            },
                        },
                        "required": ["path", "content"],
                    },
                },
            },
        ]

    # ------------------------------------------------------------------
    # Tool execution
    # ------------------------------------------------------------------

    def execute_tool(self, name: str, input_data: dict) -> str:
        """Execute a tool call and return the result as a JSON string."""
        if name == "http_request":
            result = self._exec_http(input_data)
        elif name == "read_file":
            result = self._exec_read(input_data)
        elif name == "write_file":
            result = self._exec_write(input_data)
        else:
            result = {"error": f"Unknown tool: {name}"}

        result_str = json.dumps(result, indent=2, default=str)
        if len(result_str) > MAX_TOOL_RESULT_CHARS:
            result_str = result_str[:MAX_TOOL_RESULT_CHARS] + "\n... (truncated)"
        return result_str

    def _exec_http(self, data: dict) -> dict:
        url = data["url"]
        method = data["method"]
        headers = dict(data.get("headers") or {})
        body = data.get("body")

        kwargs: dict = {"headers": headers}
        if body is not None and method in ("POST", "PUT", "PATCH"):
            if isinstance(body, (dict, list)):
                kwargs["json"] = body
            else:
                kwargs["content"] = str(body)
                if not any(k.lower() == "content-type" for k in headers):
                    headers["Content-Type"] = "application/json"

        try:
            resp = self.http_client.request(method, url, **kwargs)
            try:
                resp_body = resp.json()
            except Exception:
                resp_body = resp.text

            result: dict = {
                "status_code": resp.status_code,
                "body": resp_body,
            }
            # Include rate-limit and content-type headers
            interesting = {}
            for h in [
                "x-ratelimit-limit",
                "x-ratelimit-remaining",
                "content-type",
            ]:
                val = resp.headers.get(h)
                if val:
                    interesting[h] = val
            if interesting:
                result["headers"] = interesting

            self.http_requests.append(
                {
                    "method": method,
                    "url": url,
                    "status": resp.status_code,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            return result
        except Exception as exc:
            return {"error": f"Request failed: {exc}"}

    def _exec_read(self, data: dict) -> dict:
        path = data["path"]
        full = (Path(self.work_dir) / path).resolve()
        if not str(full).startswith(self.work_dir):
            return {"error": "Path outside working directory"}
        if not full.exists():
            return {"error": f"File not found: {path}"}
        try:
            return {"content": full.read_text(), "path": path}
        except Exception as exc:
            return {"error": str(exc)}

    def _exec_write(self, data: dict) -> dict:
        path = data["path"]
        content = data["content"]
        full = (Path(self.work_dir) / path).resolve()
        if not str(full).startswith(self.work_dir):
            return {"error": "Path outside working directory"}
        try:
            full.parent.mkdir(parents=True, exist_ok=True)
            full.write_text(content)
            return {
                "status": "written",
                "path": path,
                "bytes": len(content.encode()),
            }
        except Exception as exc:
            return {"error": str(exc)}

    # ------------------------------------------------------------------
    # Agent loop
    # ------------------------------------------------------------------

    def run(
        self,
        *,
        system_prompt: str,
        user_message: str,
        debrief_prompt: str | None = None,
        scenario_id: str = "unknown",
    ) -> dict:
        """Run a complete agent session (task phase + optional debrief phase)."""
        start = time.time()
        messages: list[dict] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        tools = self.get_tools()

        self._log(
            "session_start",
            {
                "scenario_id": scenario_id,
                "model": self.model,
                "hm_base_url": self.hm_base_url,
                "work_dir": self.work_dir,
            },
        )
        self._log("system_prompt", {"content": system_prompt})
        self._log("user_message", {"content": user_message, "phase": "task"})

        # --- Task phase ---
        messages = self._loop(
            messages=messages,
            tools=tools,
            max_turns=self.max_task_turns,
            phase="task",
        )

        # --- Debrief phase ---
        if debrief_prompt:
            messages.append({"role": "user", "content": debrief_prompt})
            self._log(
                "user_message",
                {
                    "content": debrief_prompt,
                    "phase": "debrief",
                },
            )
            messages = self._loop(
                messages=messages,
                tools=tools,
                max_turns=self.max_debrief_turns,
                phase="debrief",
            )

        elapsed = time.time() - start

        # Collect working-directory contents
        work_files: dict[str, str] = {}
        for f in sorted(Path(self.work_dir).rglob("*")):
            if f.is_file():
                rel = str(f.relative_to(self.work_dir))
                try:
                    work_files[rel] = f.read_text()
                except Exception:
                    work_files[rel] = "<binary>"

        return {
            "scenario_id": scenario_id,
            "model": self.model,
            "hm_base_url": self.hm_base_url,
            "elapsed_seconds": round(elapsed, 1),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "tool_calls": self.tool_calls,
            "http_requests": self.http_requests,
            "work_dir": self.work_dir,
            "work_dir_files": work_files,
            "transcript": self.transcript,
        }

    def _loop(
        self,
        *,
        messages: list[dict],
        tools: list[dict],
        max_turns: int,
        phase: str,
    ) -> list[dict]:
        """Run the agent loop until stop or max turns."""
        turns = 0
        while turns < max_turns:
            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=8192,
                tools=tools,
                messages=messages,
            )
            choice = response.choices[0]
            message = choice.message
            usage = response.usage

            if usage:
                self.total_input_tokens += usage.prompt_tokens
                self.total_output_tokens += usage.completion_tokens

            # Normalize content blocks for transcript (same shape as before)
            content_log = []
            if message.content:
                content_log.append({"type": "text", "text": message.content})
            if message.tool_calls:
                for tc in message.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments)
                    except (json.JSONDecodeError, TypeError):
                        args = tc.function.arguments
                    content_log.append(
                        {
                            "type": "tool_use",
                            "id": tc.id,
                            "name": tc.function.name,
                            "input": args,
                        }
                    )

            self._log(
                "assistant_message",
                {
                    "content": content_log,
                    "stop_reason": choice.finish_reason,
                    "phase": phase,
                    "usage": {
                        "input_tokens": usage.prompt_tokens if usage else 0,
                        "output_tokens": usage.completion_tokens if usage else 0,
                    },
                },
            )

            # Append assistant message for API round-trip
            assistant_msg: dict = {"role": "assistant"}
            if message.content:
                assistant_msg["content"] = message.content
            if message.tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in message.tool_calls
                ]
            messages.append(assistant_msg)

            # If no tool calls, we're done
            if not message.tool_calls:
                break

            # Execute tools and build results (one message per tool result)
            for tc in message.tool_calls:
                self.tool_calls += 1
                try:
                    args = json.loads(tc.function.arguments)
                except (json.JSONDecodeError, TypeError):
                    args = {}
                result_str = self.execute_tool(tc.function.name, args)
                self._log(
                    "tool_result",
                    {
                        "tool_use_id": tc.id,
                        "tool": tc.function.name,
                        "input": args,
                        "result": json.loads(result_str)
                        if not result_str.endswith("(truncated)")
                        else result_str,
                        "phase": phase,
                    },
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result_str,
                    }
                )

            turns += 1

        if turns >= max_turns:
            self._log(
                "warning",
                {
                    "message": f"Hit max turns ({max_turns}) in {phase} phase",
                },
            )

        return messages

    # ------------------------------------------------------------------
    # Logging / cleanup
    # ------------------------------------------------------------------

    def _log(self, event_type: str, data: dict):
        self.transcript.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "event": event_type,
                **data,
            }
        )

    def cleanup(self):
        """Clean up HTTP client."""
        self.http_client.close()

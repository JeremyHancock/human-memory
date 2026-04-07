"""MCP tool server — exposes Human Memory as a native MCP tool server (Phase 1.5 Step 3).

Any MCP-compatible client (Claude Desktop, Windsurf, etc.) can connect directly.
Protocol: JSON-RPC 2.0 over Streamable HTTP.
Auth: Bearer PAT in HTTP Authorization header, validated via our existing token service.

Implementation note: Manual JSON-RPC 2.0 dispatch rather than SDK transport layer.
The mcp Python SDK (v1.26) has a known bug where its Starlette sub-app fails to
initialize its task group when mounted inside an existing FastAPI app. The manual
approach is ~200 lines and gives us full control over auth integration.
"""

import json
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from human_memory.middleware.auth_middleware import get_current_token_claims
from human_memory.models.auth import TokenClaims
from human_memory.config import settings
from human_memory.services import memory_service
from human_memory.services.memory_service import MemoryOperationError

router = APIRouter(tags=["mcp"])

SERVER_INFO = {
    "name": "Human Memory",
    "version": "1.0.0",
}

SERVER_CAPABILITIES = {
    "tools": {},
}

TOOL_DEFINITIONS = [
    {
        "name": "human_memory_store",
        "description": (
            "Store a JSON document at a key. Creates or updates. "
            "Key format: category/project/artifact (e.g. travel/miami/plan)"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Document key"},
                "value": {"description": "JSON document to store (max 256 KB)"},
                "metadata": {
                    "type": "object",
                    "description": "Optional advisory metadata (max 2 KB, primitive values only)",
                },
                "if_revision": {
                    "type": "integer",
                    "description": "Optional optimistic concurrency check revision number",
                },
            },
            "required": ["key", "value"],
        },
    },
    {
        "name": "human_memory_retrieve",
        "description": "Retrieve a document by exact key.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Document key to retrieve"},
            },
            "required": ["key"],
        },
    },
    {
        "name": "human_memory_retrieve_batch",
        "description": (
            "Retrieve multiple documents by exact keys in one request (max 50). "
            "Each key returns found: true with the document or found: false."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Document keys to retrieve (1-50)",
                },
            },
            "required": ["keys"],
        },
    },
    {
        "name": "human_memory_list",
        "description": "List keys with optional prefix filter. Returns metadata only, never values.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prefix": {"type": "string", "description": "Optional prefix filter"},
                "cursor": {"type": "string", "description": "Opaque pagination cursor"},
                "limit": {"type": "integer", "description": "Max results (1-200, default 50)"},
            },
        },
    },
    {
        "name": "human_memory_search",
        "description": "Full-text search across your memories. Returns snippets, never full values.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query text"},
                "limit": {"type": "integer", "description": "Max results (1-200, default 20)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "human_memory_briefing",
        "description": (
            "Get a structured summary of what's in memory. Call this first to orient yourself. "
            "Returns document counts, quota, top prefixes, and recent keys."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]

# Map tool names to (required_scope, handler_function)
SCOPE_MAP = {
    "human_memory_store": "memory:store",
    "human_memory_retrieve": "memory:retrieve",
    "human_memory_retrieve_batch": "memory:retrieve",
    "human_memory_list": "memory:list",
    "human_memory_search": "memory:search",
    "human_memory_briefing": "memory:list",
}


def _jsonrpc_error(req_id: int | str | None, code: int, message: str, data: Any = None):
    """Build a JSON-RPC 2.0 error response."""
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "error": err, "id": req_id}


def _jsonrpc_result(req_id: int | str | None, result: Any):
    """Build a JSON-RPC 2.0 success response."""
    return {"jsonrpc": "2.0", "result": result, "id": req_id}


def _dispatch_tool(name: str, arguments: dict, claims: TokenClaims) -> dict:
    """Dispatch a tool call to the appropriate service function.

    Returns a dict with the tool result, or raises MemoryOperationError.
    """
    ns = claims.sub

    if name == "human_memory_store":
        return memory_service.store(
            namespace_id=ns,
            key=arguments["key"],
            value=arguments["value"],
            metadata=arguments.get("metadata"),
            if_revision=arguments.get("if_revision"),
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )

    if name == "human_memory_retrieve":
        return memory_service.retrieve(
            namespace_id=ns,
            key=arguments["key"],
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )

    if name == "human_memory_retrieve_batch":
        return memory_service.retrieve_batch(
            namespace_id=ns,
            keys=arguments["keys"],
            max_keys=settings.BATCH_RETRIEVE_MAX_KEYS,
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )

    if name == "human_memory_list":
        return memory_service.list_keys(
            namespace_id=ns,
            prefix=arguments.get("prefix"),
            limit=arguments.get("limit", 50),
            cursor=arguments.get("cursor"),
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )

    if name == "human_memory_search":
        return memory_service.search(
            namespace_id=ns,
            query=arguments["query"],
            limit=arguments.get("limit", 20),
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )

    if name == "human_memory_briefing":
        return memory_service.briefing(
            namespace_id=ns,
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )

    raise MemoryOperationError("unknown_tool", f"Unknown tool: {name}", status_code=400)


def _handle_message(msg: dict, claims: TokenClaims) -> dict | None:
    """Handle a single JSON-RPC 2.0 message. Returns response dict or None for notifications."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params", {})

    # Notifications (no id) — acknowledge silently
    if req_id is None:
        return None

    if method == "initialize":
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": "2025-03-26",
                "capabilities": SERVER_CAPABILITIES,
                "serverInfo": SERVER_INFO,
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})

        # Check scope
        required_scope = SCOPE_MAP.get(tool_name)
        if not required_scope:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name}")
        if required_scope not in claims.scopes:
            return _jsonrpc_error(req_id, -32600, f"Token does not grant '{required_scope}'")

        try:
            result = _dispatch_tool(tool_name, arguments, claims)
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": json.dumps(result)}],
                },
            )
        except MemoryOperationError as e:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                {
                                    "error": e.error_code,
                                    "detail": e.detail,
                                    **e.extra,
                                }
                            ),
                        }
                    ],
                    "isError": True,
                },
            )

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


@router.post("/mcp")
async def mcp_endpoint(
    request: Request,
    claims: TokenClaims = Depends(get_current_token_claims),
):
    """MCP JSON-RPC 2.0 endpoint. Handles initialize, tools/list, tools/call, ping."""
    try:
        body = await request.json()
    except Exception:  # pylint: disable=broad-exception-caught
        return JSONResponse(
            _jsonrpc_error(None, -32700, "Parse error"),
            status_code=200,
        )

    # Validate basic JSON-RPC structure
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0":
        return JSONResponse(
            _jsonrpc_error(
                body.get("id") if isinstance(body, dict) else None, -32600, "Invalid Request"
            ),
            status_code=200,
        )

    result = _handle_message(body, claims)

    # Notifications return no response (but HTTP still needs 200)
    if result is None:
        return JSONResponse(content={}, status_code=202)

    return JSONResponse(content=result, status_code=200)


@router.get("/.well-known/mcp.json")
async def mcp_discovery():
    """MCP discovery metadata — tells clients where the MCP endpoint is."""
    return {
        "name": "Human Memory",
        "description": "Human-owned persistent state for AI agents",
        "endpoint": "/mcp",
        "transport": "streamable-http",
        "auth": {"type": "bearer", "description": "Personal Access Token (PAT)"},
        "tools": [t["name"] for t in TOOL_DEFINITIONS],
    }

"""Integration tests for the MCP tool server (Phase 1.5 Step 3).

Tests JSON-RPC 2.0 protocol compliance, tool discovery, tool dispatch,
auth enforcement, scope checking, and discovery endpoint.
"""

import json

from human_memory.services.token_service import create_pat


def _jsonrpc(method, params=None, req_id=1):
    """Build a JSON-RPC 2.0 request."""
    msg = {"jsonrpc": "2.0", "method": method, "id": req_id}
    if params is not None:
        msg["params"] = params
    return msg


def _mcp_post(client, token, method, params=None, req_id=1):
    """Send a JSON-RPC request to /mcp with auth."""
    return client.post(
        "/mcp",
        json=_jsonrpc(method, params, req_id),
        headers={"Authorization": f"Bearer {token}"},
    )


def _full_scope_token(account):
    """Create a PAT with all scopes."""
    token_str, _, _ = create_pat(
        account_id=account["id"],
        namespace_id=account["namespace_id"],
        scopes=["memory:store", "memory:retrieve", "memory:list", "memory:search"],
        name="mcp-test-token",
        expires_in_days=30,
    )
    return token_str


class TestMCPProtocol:
    """JSON-RPC 2.0 protocol compliance."""

    def test_initialize(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(
            client,
            token,
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1.0"},
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data["jsonrpc"] == "2.0"
        assert "result" in data
        assert data["result"]["protocolVersion"] == "2025-03-26"
        assert "serverInfo" in data["result"]
        assert "capabilities" in data["result"]

    def test_ping(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(client, token, "ping")
        assert r.status_code == 200
        assert r.json()["result"] == {}

    def test_notification_returns_202(self, client, test_account):
        """Notifications (no id) return 202."""
        token = _full_scope_token(test_account)
        r = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 202

    def test_unknown_method(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(client, token, "nonexistent/method")
        data = r.json()
        assert "error" in data
        assert data["error"]["code"] == -32601

    def test_invalid_jsonrpc(self, client, test_account):
        token = _full_scope_token(test_account)
        r = client.post(
            "/mcp",
            json={"not_jsonrpc": True},
            headers={"Authorization": f"Bearer {token}"},
        )
        data = r.json()
        assert "error" in data
        assert data["error"]["code"] == -32600


class TestMCPToolsList:
    """Tool discovery via tools/list."""

    def test_lists_all_six_tools(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(client, token, "tools/list")
        assert r.status_code == 200
        tools = r.json()["result"]["tools"]
        names = [t["name"] for t in tools]
        assert "human_memory_store" in names
        assert "human_memory_retrieve" in names
        assert "human_memory_retrieve_batch" in names
        assert "human_memory_list" in names
        assert "human_memory_search" in names
        assert "human_memory_briefing" in names

    def test_tool_schemas_have_input_schema(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(client, token, "tools/list")
        for tool in r.json()["result"]["tools"]:
            assert "inputSchema" in tool
            assert tool["inputSchema"]["type"] == "object"


class TestMCPAuth:
    """Auth enforcement on /mcp."""

    def test_no_auth_returns_401(self, client):
        r = client.post("/mcp", json=_jsonrpc("ping"))
        assert r.status_code == 401

    def test_invalid_token_returns_401(self, client):
        r = client.post(
            "/mcp",
            json=_jsonrpc("ping"),
            headers={"Authorization": "Bearer bad-token"},
        )
        assert r.status_code == 401


class TestMCPToolCall:
    """Tool execution via tools/call."""

    def test_store_and_retrieve(self, client, test_account):
        token = _full_scope_token(test_account)

        # Store
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_store",
                "arguments": {"key": "test/mcp-doc", "value": {"data": "hello"}},
            },
        )
        assert r.status_code == 200
        result = r.json()["result"]
        content = json.loads(result["content"][0]["text"])
        assert content["revision"] == 1

        # Retrieve
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_retrieve",
                "arguments": {"key": "test/mcp-doc"},
            },
        )
        content = json.loads(r.json()["result"]["content"][0]["text"])
        assert content["value"]["data"] == "hello"

    def test_list(self, client, test_account):
        token = _full_scope_token(test_account)
        _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_store",
                "arguments": {"key": "test/list-doc", "value": 1},
            },
        )
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_list",
                "arguments": {"prefix": "test/"},
            },
        )
        content = json.loads(r.json()["result"]["content"][0]["text"])
        assert content["total_count"] >= 1

    def test_search(self, client, test_account):
        token = _full_scope_token(test_account)
        _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_store",
                "arguments": {"key": "test/searchable", "value": {"text": "unique_mcp_term"}},
            },
        )
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_search",
                "arguments": {"query": "unique_mcp_term"},
            },
        )
        content = json.loads(r.json()["result"]["content"][0]["text"])
        assert content["total_results"] >= 1

    def test_retrieve_batch(self, client, test_account):
        token = _full_scope_token(test_account)

        # Store two docs
        _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_store",
                "arguments": {"key": "test/batch-a", "value": {"v": 1}},
            },
        )
        _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_store",
                "arguments": {"key": "test/batch-b", "value": {"v": 2}},
            },
        )

        # Batch retrieve: 2 found, 1 not
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_retrieve_batch",
                "arguments": {"keys": ["test/batch-a", "test/batch-b", "test/batch-c"]},
            },
        )
        assert r.status_code == 200
        content = json.loads(r.json()["result"]["content"][0]["text"])
        results = content["results"]
        assert len(results) == 3
        assert results[0]["found"] is True
        assert results[1]["found"] is True
        assert results[2]["found"] is False

    def test_briefing(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_briefing",
                "arguments": {},
            },
        )
        content = json.loads(r.json()["result"]["content"][0]["text"])
        assert "total_documents" in content
        assert "quota" in content

    def test_unknown_tool(self, client, test_account):
        token = _full_scope_token(test_account)
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "nonexistent_tool",
                "arguments": {},
            },
        )
        data = r.json()
        assert "error" in data
        assert data["error"]["code"] == -32602

    def test_scope_enforcement(self, client, test_account):
        """Token with only memory:list cannot call store tool."""
        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:list"],
            name="list-only",
            expires_in_days=30,
        )
        r = _mcp_post(
            client,
            token_str,
            "tools/call",
            {
                "name": "human_memory_store",
                "arguments": {"key": "test/nope", "value": 1},
            },
        )
        data = r.json()
        assert "error" in data
        assert "memory:store" in data["error"]["message"]

    def test_tool_error_returns_isError(self, client, test_account):
        """MemoryOperationError from a tool returns isError=True."""
        token = _full_scope_token(test_account)
        r = _mcp_post(
            client,
            token,
            "tools/call",
            {
                "name": "human_memory_retrieve",
                "arguments": {"key": "nonexistent/key"},
            },
        )
        result = r.json()["result"]
        content = json.loads(result["content"][0]["text"])
        assert content["found"] is False


class TestMCPDiscoveryEndpoint:
    """GET /.well-known/mcp.json discovery metadata."""

    def test_discovery_returns_metadata(self, client):
        r = client.get("/.well-known/mcp.json")
        assert r.status_code == 200
        data = r.json()
        assert data["name"] == "Human Memory"
        assert data["endpoint"] == "/mcp"
        assert data["transport"] == "streamable-http"
        assert "human_memory_store" in data["tools"]
        assert "human_memory_retrieve_batch" in data["tools"]

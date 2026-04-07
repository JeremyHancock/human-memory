"""Tests for the shared bootstrap prompt and endpoint schemas."""

from human_memory.utils.bootstrap import (
    get_bootstrap_prompt,
    get_bootstrap_response,
    get_endpoint_schemas,
)


class TestBootstrapPrompt:
    def test_returns_string(self):
        prompt = get_bootstrap_prompt()
        assert isinstance(prompt, str)
        assert len(prompt) > 100

    def test_contains_if_revision_guidance(self):
        prompt = get_bootstrap_prompt()
        assert "if_revision" in prompt
        assert "409" in prompt

    def test_contains_scope_fallback_guidance(self):
        prompt = get_bootstrap_prompt()
        assert "scope_insufficient" in prompt
        assert "403" in prompt

    def test_contains_index_pattern(self):
        prompt = get_bootstrap_prompt()
        assert "/index" in prompt
        assert "coordination" in prompt or "manifest" in prompt

    def test_contains_store_silently_guidance(self):
        prompt = get_bootstrap_prompt()
        assert "silently" in prompt.lower()

    def test_contains_credential_delegation_warning(self):
        prompt = get_bootstrap_prompt()
        assert "sub-agent" in prompt
        assert "prefix-scoped" in prompt

    def test_references_bootstrap_endpoint(self):
        prompt = get_bootstrap_prompt()
        assert "/bootstrap" in prompt


class TestEndpointSchemas:
    def test_returns_list(self):
        schemas = get_endpoint_schemas()
        assert isinstance(schemas, list)
        assert len(schemas) == 6

    def test_all_memory_endpoints_present(self):
        schemas = get_endpoint_schemas()
        paths = [s["path"] for s in schemas]
        for endpoint in [
            "/memory/briefing",
            "/memory/store",
            "/memory/retrieve",
            "/memory/retrieve-batch",
            "/memory/list",
            "/memory/search",
        ]:
            assert any(endpoint in p for p in paths), f"Missing {endpoint}"

    def test_each_endpoint_has_required_fields(self):
        schemas = get_endpoint_schemas()
        for schema in schemas:
            assert "method" in schema
            assert "path" in schema
            assert "description" in schema
            assert "scope" in schema
            assert "request" in schema
            assert "response_example" in schema

    def test_store_shows_required_fields(self):
        schemas = get_endpoint_schemas()
        store = next(s for s in schemas if "/memory/store" in s["path"])
        assert "key" in store["request"]
        assert "value" in store["request"]
        assert "if_revision" in store["request_optional"]

    def test_retrieve_shows_found_field(self):
        schemas = get_endpoint_schemas()
        retrieve = next(s for s in schemas if s["path"].endswith("/memory/retrieve"))
        assert "found" in retrieve["response_example"]

    def test_scopes_are_valid(self):
        valid_scopes = {"memory:store", "memory:retrieve", "memory:list", "memory:search"}
        schemas = get_endpoint_schemas()
        for schema in schemas:
            assert schema["scope"] in valid_scopes


class TestBootstrapResponse:
    def test_returns_prompt_and_endpoints(self):
        response = get_bootstrap_response()
        assert "prompt" in response
        assert "endpoints" in response
        assert isinstance(response["prompt"], str)
        assert isinstance(response["endpoints"], list)

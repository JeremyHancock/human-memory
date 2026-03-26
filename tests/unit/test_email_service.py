"""Tests for the email service."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from human_memory.services.email_service import (
    _build_email_payload,
    is_smtp_configured,
    send_magic_link_email,
)


class TestIsSmtpConfigured:
    def test_not_configured_by_default(self):
        """Test env has no SMTP credentials, so should return False."""
        assert is_smtp_configured() is False

    def test_configured_when_password_set(self, monkeypatch):
        monkeypatch.setattr(
            "human_memory.services.email_service.settings.SMTP_PASSWORD", "re_test_key"
        )
        assert is_smtp_configured() is True


class TestBuildEmailPayload:
    def test_builds_valid_payload(self):
        payload = _build_email_payload("test@example.com", "http://localhost/auth/verify?token=abc")
        assert payload["to"] == ["test@example.com"]
        assert payload["subject"] == "Your Human Memory login link"
        assert "noreply" in payload["from"]

    def test_contains_link_in_text(self):
        link = "http://localhost:8000/auth/verify?token=xyz123"
        payload = _build_email_payload("test@example.com", link)
        assert link in payload["text"]

    def test_contains_link_in_html(self):
        link = "http://localhost/verify?token=abc"
        payload = _build_email_payload("test@example.com", link)
        assert link in payload["html"]
        assert "Log in to Human Memory" in payload["html"]


class TestSendMagicLinkEmail:
    @pytest.mark.asyncio
    async def test_returns_false_when_not_configured(self):
        result = await send_magic_link_email(
            "test@example.com", "http://localhost/verify?token=abc"
        )
        assert result is False

    @pytest.mark.asyncio
    async def test_sends_when_configured(self, monkeypatch):
        monkeypatch.setattr(
            "human_memory.services.email_service.settings.SMTP_PASSWORD", "re_test_key"
        )

        mock_response = MagicMock()
        mock_response.status_code = 200

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "human_memory.services.email_service.httpx.AsyncClient", return_value=mock_client
        ):
            result = await send_magic_link_email(
                "test@example.com", "http://localhost/verify?token=abc"
            )

        assert result is True
        mock_client.post.assert_called_once()

    @pytest.mark.asyncio
    async def test_returns_false_on_api_error_after_retries(self, monkeypatch):
        monkeypatch.setattr(
            "human_memory.services.email_service.settings.SMTP_PASSWORD", "re_test_key"
        )
        monkeypatch.setattr("human_memory.services.email_service.SEND_RETRY_DELAY", 0)

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "human_memory.services.email_service.httpx.AsyncClient", return_value=mock_client
        ):
            result = await send_magic_link_email(
                "test@example.com", "http://localhost/verify?token=abc"
            )

        assert result is False
        assert mock_client.post.call_count == 3

    @pytest.mark.asyncio
    async def test_returns_false_on_connection_error_after_retries(self, monkeypatch):
        monkeypatch.setattr(
            "human_memory.services.email_service.settings.SMTP_PASSWORD", "re_test_key"
        )
        monkeypatch.setattr("human_memory.services.email_service.SEND_RETRY_DELAY", 0)

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(side_effect=ConnectionError("Network unreachable"))
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "human_memory.services.email_service.httpx.AsyncClient", return_value=mock_client
        ):
            result = await send_magic_link_email(
                "test@example.com", "http://localhost/verify?token=abc"
            )

        assert result is False
        assert mock_client.post.call_count == 3

    @pytest.mark.asyncio
    async def test_succeeds_after_retry(self, monkeypatch):
        """API fails twice then succeeds on third attempt."""
        monkeypatch.setattr(
            "human_memory.services.email_service.settings.SMTP_PASSWORD", "re_test_key"
        )
        monkeypatch.setattr("human_memory.services.email_service.SEND_RETRY_DELAY", 0)

        fail_response = MagicMock()
        fail_response.status_code = 500
        fail_response.text = "Error"

        ok_response = MagicMock()
        ok_response.status_code = 200

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(side_effect=[fail_response, fail_response, ok_response])
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)

        with patch(
            "human_memory.services.email_service.httpx.AsyncClient", return_value=mock_client
        ):
            result = await send_magic_link_email(
                "test@example.com", "http://localhost/verify?token=abc"
            )

        assert result is True
        assert mock_client.post.call_count == 3

"""Tests for the email service."""

from unittest.mock import AsyncMock, patch

import pytest

from human_memory.services.email_service import (
    _build_magic_link_email,
    is_smtp_configured,
    send_magic_link_email,
)


class TestIsSmtpConfigured:
    def test_not_configured_by_default(self):
        """Test env has no SMTP credentials, so should return False."""
        assert is_smtp_configured() is False

    def test_configured_when_credentials_set(self, monkeypatch):
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_HOST", "smtp.example.com")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_USERNAME", "user")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_PASSWORD", "pass")
        assert is_smtp_configured() is True


class TestBuildMagicLinkEmail:
    def test_builds_valid_email(self):
        msg = _build_magic_link_email("test@example.com", "http://localhost/auth/verify?token=abc")
        assert msg["To"] == "test@example.com"
        assert msg["Subject"] == "Your Human Memory login link"
        assert "Human Memory" in msg["From"] or "noreply" in msg["From"]

    def test_contains_link_in_body(self):
        link = "http://localhost:8000/auth/verify?token=xyz123"
        msg = _build_magic_link_email("test@example.com", link)
        # Plain text part should contain the link
        body = msg.get_body(preferencelist=("plain",))
        assert link in body.get_content()

    def test_has_html_alternative(self):
        msg = _build_magic_link_email("test@example.com", "http://localhost/verify?token=abc")
        html_body = msg.get_body(preferencelist=("html",))
        assert html_body is not None
        assert "Log in to Human Memory" in html_body.get_content()


class TestSendMagicLinkEmail:
    @pytest.mark.asyncio
    async def test_returns_false_when_not_configured(self):
        result = await send_magic_link_email("test@example.com", "http://localhost/verify?token=abc")
        assert result is False

    @pytest.mark.asyncio
    async def test_sends_when_configured(self, monkeypatch):
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_HOST", "smtp.example.com")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_USERNAME", "user")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_PASSWORD", "pass")

        mock_send = AsyncMock()
        with patch("human_memory.services.email_service.aiosmtplib.send", mock_send):
            result = await send_magic_link_email("test@example.com", "http://localhost/verify?token=abc")

        assert result is True
        mock_send.assert_called_once()

    @pytest.mark.asyncio
    async def test_returns_false_on_smtp_error_after_retries(self, monkeypatch):
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_HOST", "smtp.example.com")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_USERNAME", "user")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_PASSWORD", "pass")
        monkeypatch.setattr("human_memory.services.email_service.SMTP_RETRY_DELAY", 0)

        mock_send = AsyncMock(side_effect=ConnectionRefusedError("SMTP unavailable"))
        with patch("human_memory.services.email_service.aiosmtplib.send", mock_send):
            result = await send_magic_link_email("test@example.com", "http://localhost/verify?token=abc")

        assert result is False
        assert mock_send.call_count == 3  # All 3 attempts failed

    @pytest.mark.asyncio
    async def test_succeeds_after_retry(self, monkeypatch):
        """SMTP fails twice then succeeds on third attempt."""
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_HOST", "smtp.example.com")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_USERNAME", "user")
        monkeypatch.setattr("human_memory.services.email_service.settings.SMTP_PASSWORD", "pass")
        monkeypatch.setattr("human_memory.services.email_service.SMTP_RETRY_DELAY", 0)

        mock_send = AsyncMock(side_effect=[
            ConnectionRefusedError("SMTP unavailable"),
            ConnectionRefusedError("SMTP unavailable"),
            None,  # Success on third attempt
        ])
        with patch("human_memory.services.email_service.aiosmtplib.send", mock_send):
            result = await send_magic_link_email("test@example.com", "http://localhost/verify?token=abc")

        assert result is True
        assert mock_send.call_count == 3

"""Email service: send magic link emails via Resend HTTP API (or SMTP fallback)."""

import asyncio

import httpx
import structlog

from human_memory.config import settings

SEND_MAX_ATTEMPTS = 3
SEND_RETRY_DELAY = 1.0  # seconds

log = structlog.get_logger()

RESEND_API_URL = "https://api.resend.com/emails"


def is_smtp_configured() -> bool:
    """Check if email sending is configured (Resend API key or SMTP)."""
    return bool(settings.SMTP_PASSWORD)


def _build_email_payload(to_email: str, magic_link: str) -> dict:
    """Build the Resend API payload for a magic link email."""
    expiry_minutes = settings.MAGIC_LINK_EXPIRY // 60
    return {
        "from": settings.SMTP_FROM_EMAIL,
        "to": [to_email],
        "subject": "Your Human Memory login link",
        "text": (
            f"Hi,\n\n"
            f"Click the link below to log in to Human Memory:\n\n"
            f"{magic_link}\n\n"
            f"This link expires in {expiry_minutes} minutes.\n\n"
            f"If you didn't request this, you can safely ignore this email.\n\n"
            f"— Human Memory"
        ),
        "html": (
            f'<html><body style="font-family: -apple-system, system-ui, sans-serif; '
            f'color: #333; max-width: 480px; margin: 0 auto; padding: 2rem;">'
            f'<h2 style="color: #1a1d27;">Human Memory</h2>'
            f"<p>Click the button below to log in:</p>"
            f'<p style="margin: 1.5rem 0;">'
            f'<a href="{magic_link}" style="display: inline-block; padding: 0.75rem 1.5rem; '
            f"background: #6366f1; color: white; border-radius: 8px; "
            f'text-decoration: none; font-weight: 500;">Log in to Human Memory</a></p>'
            f'<p style="color: #888; font-size: 0.85rem;">'
            f"This link expires in {expiry_minutes} minutes.</p>"
            f'<p style="color: #888; font-size: 0.85rem;">'
            f"If you didn't request this, you can safely ignore this email.</p>"
            f'<hr style="border: none; border-top: 1px solid #eee; margin: 2rem 0;">'
            f'<p style="color: #aaa; font-size: 0.75rem;">'
            f"Human Memory — human-owned persistent state for AI agents</p>"
            f"</body></html>"
        ),
    }


async def send_magic_link_email(to_email: str, magic_link: str) -> bool:
    """Send a magic link email with retry. Returns True on success, False on failure."""
    if not is_smtp_configured():
        log.warning("email_not_configured", to=to_email)
        return False

    payload = _build_email_payload(to_email, magic_link)
    last_error = None

    for attempt in range(1, SEND_MAX_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    RESEND_API_URL,
                    headers={
                        "Authorization": f"Bearer {settings.SMTP_PASSWORD}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                if resp.status_code == 200:
                    log.info("magic_link_email_sent", to=to_email, attempt=attempt)
                    return True
                else:
                    last_error = f"HTTP {resp.status_code}: {resp.text}"
                    log.warning(
                        "magic_link_email_attempt_failed",
                        to=to_email,
                        attempt=attempt,
                        error=last_error,
                    )
        except (httpx.HTTPError, OSError, ValueError) as exc:
            last_error = str(exc)
            log.warning(
                "magic_link_email_attempt_failed",
                to=to_email,
                attempt=attempt,
                error=last_error,
            )
        if attempt < SEND_MAX_ATTEMPTS:
            await asyncio.sleep(SEND_RETRY_DELAY)

    log.error(
        "magic_link_email_failed",
        to=to_email,
        attempts=SEND_MAX_ATTEMPTS,
        error=str(last_error),
    )
    return False

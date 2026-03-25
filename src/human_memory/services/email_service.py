"""Email service: send magic link emails via SMTP."""

import asyncio
from email.message import EmailMessage

import aiosmtplib
import structlog

from human_memory.config import settings

SMTP_MAX_ATTEMPTS = 3
SMTP_RETRY_DELAY = 1.0  # seconds

log = structlog.get_logger()


def is_smtp_configured() -> bool:
    """Check if SMTP credentials are provided."""
    return bool(settings.SMTP_HOST and settings.SMTP_USERNAME and settings.SMTP_PASSWORD)


def _build_magic_link_email(to_email: str, magic_link: str) -> EmailMessage:
    """Build the magic link email message."""
    msg = EmailMessage()
    msg["Subject"] = "Your Human Memory login link"
    msg["From"] = settings.SMTP_FROM_EMAIL
    msg["To"] = to_email

    # Plain text version
    msg.set_content(f"""Hi,

Click the link below to log in to Human Memory:

{magic_link}

This link expires in {settings.MAGIC_LINK_EXPIRY // 60} minutes.

If you didn't request this, you can safely ignore this email.

— Human Memory""")

    # HTML version
    msg.add_alternative(f"""\
<html>
<body style="font-family: -apple-system, system-ui, sans-serif; color: #333; max-width: 480px; margin: 0 auto; padding: 2rem;">
    <h2 style="color: #1a1d27;">Human Memory</h2>
    <p>Click the button below to log in:</p>
    <p style="margin: 1.5rem 0;">
        <a href="{magic_link}"
           style="display: inline-block; padding: 0.75rem 1.5rem; background: #6366f1; color: white; border-radius: 8px; text-decoration: none; font-weight: 500;">
            Log in to Human Memory
        </a>
    </p>
    <p style="color: #888; font-size: 0.85rem;">This link expires in {settings.MAGIC_LINK_EXPIRY // 60} minutes.</p>
    <p style="color: #888; font-size: 0.85rem;">If you didn't request this, you can safely ignore this email.</p>
    <hr style="border: none; border-top: 1px solid #eee; margin: 2rem 0;">
    <p style="color: #aaa; font-size: 0.75rem;">Human Memory — human-owned persistent state for AI agents</p>
</body>
</html>""", subtype="html")

    return msg


async def send_magic_link_email(to_email: str, magic_link: str) -> bool:
    """Send a magic link email with retry. Returns True on success, False on failure."""
    if not is_smtp_configured():
        log.warning("smtp_not_configured", to=to_email)
        return False

    msg = _build_magic_link_email(to_email, magic_link)
    last_error = None

    for attempt in range(1, SMTP_MAX_ATTEMPTS + 1):
        try:
            await aiosmtplib.send(
                msg,
                hostname=settings.SMTP_HOST,
                port=settings.SMTP_PORT,
                username=settings.SMTP_USERNAME,
                password=settings.SMTP_PASSWORD,
                use_tls=settings.SMTP_USE_TLS,
                start_tls=settings.SMTP_START_TLS,
            )
            log.info("magic_link_email_sent", to=to_email, attempt=attempt)
            return True
        except Exception as exc:
            last_error = exc
            log.warning("magic_link_email_attempt_failed", to=to_email, attempt=attempt, error=str(exc))
            if attempt < SMTP_MAX_ATTEMPTS:
                await asyncio.sleep(SMTP_RETRY_DELAY)

    log.error("magic_link_email_failed", to=to_email, attempts=SMTP_MAX_ATTEMPTS, error=str(last_error))
    return False

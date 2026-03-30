"""Auth routes: magic link login/signup, session management, PAT CRUD (Steps 8–9)."""

import logging

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from human_memory.config import settings
from human_memory.models.auth import LoginRequest, PATCreateRequest
from human_memory.services import account_service, token_service
from human_memory.services.email_service import is_smtp_configured, send_magic_link_email
from human_memory.utils.csrf import validate_csrf_token

logger = logging.getLogger(__name__)

templates = Jinja2Templates(directory="templates")

router = APIRouter(tags=["auth"])


def _get_session_account(session_id: str | None = Cookie(None, alias="hm_session")):
    """Dependency: get account from session cookie or raise 401."""
    if not session_id:
        return None
    session = account_service.validate_session(session_id)
    if not session:
        return None
    account = account_service.get_account_by_id(session["account_id"])
    return account


def _require_session(account=Depends(_get_session_account)):
    """Dependency: require valid session."""
    if account is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return account


async def _verify_csrf(
    request: Request,
    session_id: str | None = Cookie(None, alias="hm_session"),
):
    """Verify CSRF token on POST requests (header or form field)."""
    if not session_id:
        raise HTTPException(status_code=403, detail="No session")
    token = request.headers.get("X-CSRF-Token", "")
    if not token:
        content_type = request.headers.get("content-type", "")
        if "form" in content_type:
            form = await request.form()
            token = form.get("_csrf_token", "")
    if not validate_csrf_token(session_id, token):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


# --- Magic Link Auth ---


@router.get("/auth/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Render the login page."""
    return templates.TemplateResponse(request, "auth/login.html", {"account": None})


@router.post("/auth/login")
async def login(request: LoginRequest):
    """Send a magic link to the provided email."""
    email = account_service.normalize_email(request.email)
    token = account_service.generate_magic_link_token(email)
    magic_link = f"{settings.BASE_URL}/auth/verify?token={token}"

    response = {"status": "magic_link_sent", "detail": "Check your email for a login link."}

    if is_smtp_configured():
        sent = await send_magic_link_email(email, magic_link)
        if not sent:
            raise HTTPException(
                status_code=502,
                detail="Email delivery failed. Please try again in a moment.",
            )
    else:
        # SMTP not configured — fail closed in production
        if settings.BASE_URL.startswith("https"):
            logger.critical(
                "SMTP not configured but BASE_URL is HTTPS (%s). "
                "Cannot send magic link. Returning 503.",
                settings.BASE_URL,
            )
            raise HTTPException(
                status_code=503,
                detail="Email delivery is not configured. Contact the administrator.",
            )
        # Dev mode only: return the link directly
        response["_dev_link"] = magic_link

    return response


@router.get("/auth/verify")
async def verify_magic_link(token: str):
    """Verify a magic link token, create account if needed, set session cookie."""
    email = account_service.verify_magic_link_token(token)
    if email is None:
        raise HTTPException(status_code=400, detail="Invalid or expired magic link")

    # Get or create account
    account = account_service.get_account_by_email(email)
    if account is None:
        account = account_service.create_account(email)

    # Create session
    session = account_service.create_session(account["id"])

    response = RedirectResponse(url="/dashboard", status_code=303)
    response.set_cookie(
        key="hm_session",
        value=session["session_id"],
        httponly=True,
        samesite="lax",
        max_age=settings.SESSION_EXPIRY,
        secure=settings.BASE_URL.startswith("https"),
    )
    return response


@router.post("/auth/logout", dependencies=[Depends(_verify_csrf)])
async def logout(session_id: str | None = Cookie(None, alias="hm_session")):
    """Clear session cookie and delete session."""
    if session_id:
        account_service.delete_session(session_id)
    response = RedirectResponse(url="/auth/login", status_code=303)
    response.delete_cookie("hm_session")
    return response


# --- PAT Management (API) ---


@router.post("/api/tokens", dependencies=[Depends(_verify_csrf)])
async def create_pat(
    request: PATCreateRequest,
    account=Depends(_require_session),
):
    """Create a new Personal Access Token. Token value displayed once."""
    try:
        token_str, jti, expires_at = token_service.create_pat(
            account_id=account["id"],
            namespace_id=account["namespace_id"],
            scopes=request.scopes,
            name=request.name,
            expires_in_days=request.expires_in_days,
            prefixes=request.prefixes,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    return {
        "token": token_str,
        "jti": jti,
        "name": request.name,
        "scopes": request.scopes,
        "prefixes": request.prefixes,
        "expires_at": expires_at,
    }


@router.get("/api/tokens")
async def list_pats(account=Depends(_require_session)):
    """List all active PATs for the current account."""
    pats = token_service.list_pats_for_account(account["id"])
    return {"tokens": pats}


@router.post("/api/tokens/{jti}/revoke", dependencies=[Depends(_verify_csrf)])
async def revoke_pat(jti: str, account=Depends(_require_session)):
    """Revoke a PAT by its jti."""
    # Verify the PAT belongs to this account
    pats = token_service.list_pats_for_account(account["id"])
    pat = next((p for p in pats if p["jti"] == jti), None)
    if pat is None:
        raise HTTPException(status_code=404, detail="Token not found")

    token_service.revoke_token(jti, pat["expires_at"])
    return {"status": "revoked", "jti": jti}

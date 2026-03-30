"""Server-rendered dashboard routes (Steps 10–12)."""

import json

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from human_memory.config import settings
from human_memory.services import (
    account_service,
    audit_service,
    memory_service,
    namespace_service,
    token_service,
)
from human_memory.utils.csrf import generate_csrf_token, validate_csrf_token

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

templates = Jinja2Templates(directory="templates")


def _get_session_account(session_id: str | None = Cookie(None, alias="hm_session")):
    """Dependency: get account from session cookie."""
    if not session_id:
        return None
    session = account_service.validate_session(session_id)
    if not session:
        return None
    return account_service.get_account_by_id(session["account_id"])


def _require_session(account=Depends(_get_session_account)):
    """Dependency: require valid session, redirect to login if not."""
    if account is None:
        raise HTTPException(status_code=302, headers={"Location": "/auth/login"})
    return account


def _get_csrf_token(session_id: str | None = Cookie(None, alias="hm_session")) -> str:
    """Get the CSRF token for the current session."""
    if not session_id:
        return ""
    return generate_csrf_token(session_id)


async def _verify_csrf(
    request: Request,
    session_id: str | None = Cookie(None, alias="hm_session"),
):
    """Verify CSRF token on POST requests."""
    if not session_id:
        raise HTTPException(status_code=403, detail="No session")
    # Try header first (fetch-based JS)
    token = request.headers.get("X-CSRF-Token", "")
    if not token:
        # Try form body
        content_type = request.headers.get("content-type", "")
        if "form" in content_type:
            form = await request.form()
            token = form.get("_csrf_token", "")
    if not validate_csrf_token(session_id, token):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


@router.get("", response_class=HTMLResponse)
async def overview(request: Request, account=Depends(_require_session)):
    """Dashboard overview: usage stats, active PATs, recent activity."""
    usage = namespace_service.get_namespace_usage(account["namespace_id"])
    pats = token_service.list_pats_for_account(account["id"])
    audit = audit_service.get_audit_log(account["namespace_id"], limit=10)

    # Get top prefixes via shared helper
    prefix_entries = memory_service.get_top_prefixes(account["namespace_id"], max_prefixes=5)
    top_prefixes = [(p["prefix"], p["count"]) for p in prefix_entries]

    return templates.TemplateResponse(
        request,
        "dashboard/overview.html",
        {
            "account": account,
            "usage": usage,
            "pats_count": len(pats),
            "recent_activity": audit["entries"][:5],
            "top_prefixes": top_prefixes,
            "total_keys": usage["document_count"],
        },
    )


@router.get("/browse", response_class=HTMLResponse)
async def browse(
    request: Request,
    prefix: str = Query("", alias="prefix"),
    cursor: str | None = Query(None),
    deleted: int | None = Query(None),
    account=Depends(_require_session),
    csrf_token: str = Depends(_get_csrf_token),
):
    """Browse keys by prefix."""
    result = memory_service.list_keys(
        account["namespace_id"],
        prefix=prefix or None,
        limit=50,
        cursor=cursor,
    )
    return templates.TemplateResponse(
        request,
        "dashboard/browse.html",
        {
            "account": account,
            "keys": result["keys"],
            "next_cursor": result["next_cursor"],
            "total_count": result["total_count"],
            "current_prefix": prefix,
            "deleted_count": deleted,
            "csrf_token": csrf_token,
        },
    )


@router.get("/document/{key:path}", response_class=HTMLResponse)
async def view_document(
    request: Request,
    key: str,
    account=Depends(_require_session),
    csrf_token: str = Depends(_get_csrf_token),
):
    """View a single document."""
    result = memory_service.retrieve(account["namespace_id"], key)
    if not result["found"]:
        raise HTTPException(status_code=404, detail="Document not found")

    formatted_value = json.dumps(result["value"], indent=2, ensure_ascii=False)

    return templates.TemplateResponse(
        request,
        "dashboard/document.html",
        {
            "account": account,
            "key": key,
            "value_formatted": formatted_value,
            "revision": result["revision"],
            "size_bytes": result["size_bytes"],
            "updated_at": result["updated_at"],
            "metadata": result.get("metadata"),
            "csrf_token": csrf_token,
        },
    )


@router.post("/document/{key:path}/delete", dependencies=[Depends(_verify_csrf)])
async def delete_document(key: str, account=Depends(_require_session)):
    """Delete a document (human-only)."""
    deleted = memory_service.delete_key(account["namespace_id"], key)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")
    return RedirectResponse(url="/dashboard/browse", status_code=303)


@router.post("/browse/delete", dependencies=[Depends(_verify_csrf)])
async def bulk_delete(request: Request, account=Depends(_require_session)):
    """Bulk delete documents by prefix or all (human-only)."""
    form = await request.form()
    prefix = form.get("prefix", "").strip()
    delete_all = form.get("delete_all", "")

    if delete_all:
        count = memory_service.delete_by_prefix(account["namespace_id"], prefix=None)
    elif prefix:
        count = memory_service.delete_by_prefix(account["namespace_id"], prefix=prefix)
    else:
        return RedirectResponse(url="/dashboard/browse", status_code=303)

    return RedirectResponse(url=f"/dashboard/browse?deleted={count}", status_code=303)


@router.get("/tokens", response_class=HTMLResponse)
async def tokens_page(
    request: Request,
    account=Depends(_require_session),
    csrf_token: str = Depends(_get_csrf_token),
):
    """PAT management page."""
    pats = token_service.list_pats_for_account(account["id"])
    return templates.TemplateResponse(
        request,
        "dashboard/tokens.html",
        {
            "account": account,
            "tokens": pats,
            "csrf_token": csrf_token,
        },
    )


@router.get("/tokens/create", response_class=HTMLResponse)
async def create_token_page(request: Request, account=Depends(_require_session)):
    """PAT creation form."""
    return templates.TemplateResponse(
        request,
        "dashboard/token_create.html",
        {
            "account": account,
        },
    )


@router.get("/audit", response_class=HTMLResponse)
async def audit_page(
    request: Request,
    cursor: str | None = Query(None),
    account=Depends(_require_session),
):
    """Audit trail page."""
    result = audit_service.get_audit_log(
        account["namespace_id"],
        limit=50,
        cursor=cursor,
    )
    return templates.TemplateResponse(
        request,
        "dashboard/audit.html",
        {
            "account": account,
            "entries": result["entries"],
            "next_cursor": result["next_cursor"],
        },
    )


@router.get("/setup", response_class=HTMLResponse)
async def setup_guide(request: Request, account=Depends(_require_session)):
    """Setup guide with bootstrap prompt."""
    bootstrap_prompt = f"""You have access to Human Memory — a human-owned persistent workspace that survives across sessions and agents.

Use the token provided in your configuration to call the Human Memory API:

- POST {settings.BASE_URL}/memory/store   — store a JSON document at a key
- POST {settings.BASE_URL}/memory/retrieve — retrieve a document by exact key
- POST {settings.BASE_URL}/memory/list     — list keys by prefix (metadata only, not values)

All requests require Authorization: Bearer <your-token>.

Always use keys in this exact format:
{{category}}/{{project-or-workflow}}/{{artifact}}
Examples:
- travel/miami-2026/plan
- research/paper-v3/draft
- workflow/abc123/index   ← manifest pointing to other steps

First move: call POST {settings.BASE_URL}/memory/list with no prefix to see what is already stored.

If you do not have a token, ask the human to create a Personal Access Token from their Human Memory dashboard."""

    return templates.TemplateResponse(
        request,
        "dashboard/setup.html",
        {
            "account": account,
            "bootstrap_prompt": bootstrap_prompt,
            "base_url": settings.BASE_URL,
        },
    )

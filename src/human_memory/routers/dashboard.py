"""Server-rendered dashboard routes (Steps 10–12)."""

import json

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from human_memory.config import settings
from human_memory.services import account_service, audit_service, memory_service, namespace_service, token_service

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


@router.get("", response_class=HTMLResponse)
async def overview(request: Request, account=Depends(_require_session)):
    """Dashboard overview: usage stats, active PATs, recent activity."""
    usage = namespace_service.get_namespace_usage(account["namespace_id"])
    pats = token_service.list_pats_for_account(account["id"])
    audit = audit_service.get_audit_log(account["namespace_id"], limit=10)

    # Get top prefixes
    keys_result = memory_service.list_keys(account["namespace_id"], limit=200)
    prefixes: dict[str, int] = {}
    for k in keys_result["keys"]:
        parts = k["key"].split("/")
        if len(parts) > 1:
            prefix = parts[0] + "/"
            prefixes[prefix] = prefixes.get(prefix, 0) + 1

    top_prefixes = sorted(prefixes.items(), key=lambda x: -x[1])[:5]

    return templates.TemplateResponse("dashboard/overview.html", {
        "request": request,
        "account": account,
        "usage": usage,
        "pats_count": len(pats),
        "recent_activity": audit["entries"][:5],
        "top_prefixes": top_prefixes,
        "total_keys": keys_result["total_count"],
    })


@router.get("/browse", response_class=HTMLResponse)
async def browse(
    request: Request,
    prefix: str = Query("", alias="prefix"),
    cursor: str | None = Query(None),
    account=Depends(_require_session),
):
    """Browse keys by prefix."""
    result = memory_service.list_keys(
        account["namespace_id"],
        prefix=prefix or None,
        limit=50,
        cursor=cursor,
    )
    return templates.TemplateResponse("dashboard/browse.html", {
        "request": request,
        "account": account,
        "keys": result["keys"],
        "next_cursor": result["next_cursor"],
        "total_count": result["total_count"],
        "current_prefix": prefix,
    })


@router.get("/document/{key:path}", response_class=HTMLResponse)
async def view_document(request: Request, key: str, account=Depends(_require_session)):
    """View a single document."""
    result = memory_service.retrieve(account["namespace_id"], key)
    if not result["found"]:
        raise HTTPException(status_code=404, detail="Document not found")

    formatted_value = json.dumps(result["value"], indent=2, ensure_ascii=False)

    return templates.TemplateResponse("dashboard/document.html", {
        "request": request,
        "account": account,
        "key": key,
        "value_formatted": formatted_value,
        "revision": result["revision"],
        "size_bytes": result["size_bytes"],
        "updated_at": result["updated_at"],
        "metadata": result.get("metadata"),
    })


@router.post("/document/{key:path}/delete")
async def delete_document(key: str, account=Depends(_require_session)):
    """Delete a document (human-only)."""
    deleted = memory_service.delete_key(account["namespace_id"], key)
    if not deleted:
        raise HTTPException(status_code=404, detail="Document not found")
    return RedirectResponse(url="/dashboard/browse", status_code=303)


@router.get("/tokens", response_class=HTMLResponse)
async def tokens_page(request: Request, account=Depends(_require_session)):
    """PAT management page."""
    pats = token_service.list_pats_for_account(account["id"])
    return templates.TemplateResponse("dashboard/tokens.html", {
        "request": request,
        "account": account,
        "tokens": pats,
    })


@router.get("/tokens/create", response_class=HTMLResponse)
async def create_token_page(request: Request, account=Depends(_require_session)):
    """PAT creation form."""
    return templates.TemplateResponse("dashboard/token_create.html", {
        "request": request,
        "account": account,
    })


@router.get("/audit", response_class=HTMLResponse)
async def audit_page(
    request: Request,
    cursor: str | None = Query(None),
    account=Depends(_require_session),
):
    """Audit trail page."""
    result = audit_service.get_audit_log(
        account["namespace_id"], limit=50, cursor=cursor,
    )
    return templates.TemplateResponse("dashboard/audit.html", {
        "request": request,
        "account": account,
        "entries": result["entries"],
        "next_cursor": result["next_cursor"],
    })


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

    return templates.TemplateResponse("dashboard/setup.html", {
        "request": request,
        "account": account,
        "bootstrap_prompt": bootstrap_prompt,
        "base_url": settings.BASE_URL,
    })

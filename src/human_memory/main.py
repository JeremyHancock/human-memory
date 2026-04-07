"""Human Memory — FastAPI application entry point."""

import asyncio
import logging
import os
import threading
import time as _time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from human_memory.config import VERSION, settings
from human_memory.database import get_connection, init_database
from human_memory.utils.bootstrap import get_bootstrap_response
from human_memory.mcp_server import router as mcp_router
from human_memory.middleware.replay_guard import replay_guard
from human_memory.routers import admin, auth, dashboard, integration, memory
from human_memory.routers.admin import prune_old_backups, run_backup
from human_memory.services import account_service, token_service
from human_memory.services.token_service import flush_last_used
from human_memory.utils.crypto import generate_rsa_keypair

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer()
        if settings.LOG_FORMAT == "console"
        else structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    ),
)

log = structlog.get_logger()

_app_start_time: float = 0.0
_last_checkpoint_time: str | None = None

# Thread-safe request counters
_counter_lock = threading.Lock()
_op_counts: Counter = Counter()
_status_counts: Counter = Counter()

# Path prefix → operation name mapping
_PATH_TO_OP = {
    "/memory/store": "store",
    "/memory/retrieve": "retrieve",
    "/memory/retrieve-batch": "retrieve_batch",
    "/memory/list": "list",
    "/memory/search": "search",
    "/memory/briefing": "briefing",
    "/integration/account-check": "integration_check",
    "/integration/account-create": "integration_create",
    "/integration/revoke": "integration_revoke",
}


def _sync_wal_checkpoint(mode: str = "PASSIVE") -> tuple[int, int, int]:
    """Run WAL checkpoint synchronously (for use in run_in_executor)."""
    conn = get_connection()
    try:
        result = conn.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
        return result[0], result[1], result[2]
    finally:
        conn.close()


async def _wal_checkpoint_loop():
    """Background task: periodic WAL checkpoint."""
    global _last_checkpoint_time  # pylint: disable=global-statement
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(settings.WAL_CHECKPOINT_INTERVAL_SECONDS)
        try:
            busy, log_frames, checkpointed = await loop.run_in_executor(
                None, _sync_wal_checkpoint, "PASSIVE"
            )
            with _counter_lock:
                _last_checkpoint_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            # Cleanup expired entries
            pruned = await loop.run_in_executor(None, replay_guard.cleanup_expired)
            sessions_cleaned = await loop.run_in_executor(
                None, account_service.cleanup_expired_sessions
            )
            revocations_pruned = await loop.run_in_executor(
                None, token_service.prune_expired_revocations
            )
            log.info(
                "wal_checkpoint",
                mode="passive",
                busy=busy,
                log_frames=log_frames,
                checkpointed=checkpointed,
                replay_jti_pruned=pruned,
                sessions_cleaned=sessions_cleaned,
                revocations_pruned=revocations_pruned,
            )
        except Exception:  # pylint: disable=broad-except
            log.exception("wal_checkpoint_failed")


async def _last_used_flush_loop():
    """Background task: flush batched last_used_at updates every 60s."""
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(60)
        try:
            count = await loop.run_in_executor(None, flush_last_used)
            if count > 0:
                log.debug("last_used_flushed", count=count)
        except Exception:  # pylint: disable=broad-except
            log.exception("last_used_flush_failed")


async def _backup_loop():
    """Background task: automated daily database backup with pruning."""
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(settings.BACKUP_INTERVAL_SECONDS)
        try:
            result = await loop.run_in_executor(None, run_backup)
            pruned = await loop.run_in_executor(None, prune_old_backups, settings.BACKUP_MAX_COUNT)
            log.info(
                "automated_backup",
                path=result["path"],
                size_bytes=result["size_bytes"],
                pruned_count=pruned,
            )
        except Exception:  # pylint: disable=broad-except
            log.exception("automated_backup_failed")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Application startup and shutdown."""
    global _app_start_time  # pylint: disable=global-statement

    log.info("starting_human_memory", version=VERSION)

    # Startup validation — prevent insecure production deployments
    _is_production = "localhost" not in settings.BASE_URL and "127.0.0.1" not in settings.BASE_URL
    if _is_production:
        if settings.SECRET_KEY == "change-me-in-production":
            log.critical(
                "insecure_secret_key",
                detail="SECRET_KEY is set to the default value. Refusing to start.",
                fix='Generate one with: python3 -c "import secrets; print(secrets.token_hex(32))"',
            )
            raise SystemExit(1)
        if not settings.ADMIN_API_KEY:
            log.warning(
                "admin_key_not_set",
                detail="ADMIN_API_KEY is not set. Admin endpoints (backup, freeze) will return 401.",
                fix='Generate one with: python3 -c "import secrets; print(secrets.token_hex(32))"',
            )
        if not settings.SMTP_PASSWORD:
            log.critical(
                "smtp_not_configured_in_production",
                detail="BASE_URL is HTTPS but SMTP_PASSWORD is not set. "
                "Magic link login will return 503.",
                base_url=settings.BASE_URL,
            )

    # Generate RS256 keys if not present
    generate_rsa_keypair(settings.JWT_PRIVATE_KEY_PATH, settings.JWT_PUBLIC_KEY_PATH)
    log.info("keys_ready", path=settings.JWT_PRIVATE_KEY_PATH)

    # Initialize database
    init_database()
    log.info("database_ready", path=settings.DATABASE_PATH)

    _app_start_time = _time.monotonic()
    checkpoint_task = asyncio.create_task(_wal_checkpoint_loop())
    last_used_task = asyncio.create_task(_last_used_flush_loop())
    backup_task = asyncio.create_task(_backup_loop())

    log.info(
        "startup_complete",
        version=VERSION,
        database=settings.DATABASE_PATH,
        keys=settings.JWT_PRIVATE_KEY_PATH,
        email_configured=bool(settings.SMTP_PASSWORD),
        admin_key_set=bool(settings.ADMIN_API_KEY),
        ac_integration=bool(settings.AC_SERVICE_KEY),
        base_url=settings.BASE_URL,
    )

    yield

    # Cancel background tasks
    checkpoint_task.cancel()
    last_used_task.cancel()
    backup_task.cancel()
    try:
        await checkpoint_task
    except asyncio.CancelledError:
        pass
    try:
        await last_used_task
    except asyncio.CancelledError:
        pass
    try:
        await backup_task
    except asyncio.CancelledError:
        pass

    # Final flush of last_used_at buffer
    try:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, flush_last_used)
    except Exception:  # pylint: disable=broad-except
        log.exception("shutdown_last_used_flush_failed")

    # Final WAL checkpoint on shutdown
    try:
        loop = asyncio.get_running_loop()
        busy, log_frames, checkpointed = await loop.run_in_executor(
            None, _sync_wal_checkpoint, "TRUNCATE"
        )
        if busy != 0:
            log.warning(
                "shutdown_wal_checkpoint_incomplete",
                mode="truncate",
                busy=busy,
                log_frames=log_frames,
                checkpointed=checkpointed,
            )
        else:
            log.info(
                "shutdown_wal_checkpoint",
                mode="truncate",
                busy=busy,
                log_frames=log_frames,
                checkpointed=checkpointed,
            )
    except Exception:  # pylint: disable=broad-except
        log.exception("shutdown_wal_checkpoint_failed")

    log.info("shutting_down")


app = FastAPI(
    title="Human Memory",
    description="Human-owned persistent state for AI agents",
    version=VERSION,
    lifespan=lifespan,
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

_templates = Jinja2Templates(directory="templates")


@app.get("/", response_class=HTMLResponse)
async def landing_page(request: Request):
    """Public landing page."""
    return _templates.TemplateResponse(request, "landing.html")


# Include routers
app.include_router(memory.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(admin.router)
app.include_router(integration.router)

# MCP tool server (JSON-RPC 2.0 at /mcp)
app.include_router(mcp_router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log every request with method, path, status, and latency. Update counters."""
    start = _time.monotonic()
    response = await call_next(request)
    elapsed_ms = (_time.monotonic() - start) * 1000

    path = request.url.path
    status = response.status_code

    log.info(
        "request",
        method=request.method,
        path=path,
        status=status,
        latency_ms=round(elapsed_ms, 1),
    )

    # Update counters
    with _counter_lock:
        op = _PATH_TO_OP.get(path)
        if op:
            _op_counts[op] += 1
        if 200 <= status < 300:
            _status_counts["2xx"] += 1
        elif 400 <= status < 500:
            _status_counts["4xx"] += 1
        elif 500 <= status < 600:
            _status_counts["5xx"] += 1

    return response


@app.middleware("http")
async def csrf_cookie_middleware(request: Request, call_next):
    """Set CSRF cookie on GET responses for authenticated sessions."""
    response = await call_next(request)
    if request.method == "GET":
        session_id = request.cookies.get("hm_session")
        if session_id:
            from human_memory.utils.csrf import generate_csrf_token

            csrf_token = generate_csrf_token(session_id)
            response.set_cookie(
                key="hm_csrf",
                value=csrf_token,
                httponly=False,  # JS must read this for fetch-based forms
                samesite="lax",
                secure=settings.BASE_URL.startswith("https"),
                path="/",
            )
    return response


@app.get("/health")
async def health():
    """Health check endpoint with operational info."""
    db_path = settings.DATABASE_PATH
    wal_path = db_path + "-wal"

    try:
        db_size = os.path.getsize(db_path)
    except OSError:
        db_size = 0

    try:
        wal_size = os.path.getsize(wal_path)
    except OSError:
        wal_size = 0

    uptime = round(_time.monotonic() - _app_start_time, 1) if _app_start_time > 0 else 0

    with _counter_lock:
        ops = dict(_op_counts)
        statuses = dict(_status_counts)
        checkpoint_time = _last_checkpoint_time

    # Get schema version
    try:
        conn = get_connection()
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            schema_version = row[0] if row else None
        finally:
            conn.close()
    except Exception:  # pylint: disable=broad-except
        schema_version = None

    return {
        "status": "ok",
        "version": VERSION,
        "schema_version": schema_version,
        "uptime_seconds": uptime,
        "db_size_bytes": db_size,
        "wal_size_bytes": wal_size,
        "last_checkpoint": checkpoint_time,
        "email_configured": bool(settings.SMTP_PASSWORD),
        "operations": ops,
        "status_codes": statuses,
    }


@app.get("/bootstrap")
async def bootstrap_prompt():
    """Return the bootstrap prompt and endpoint schemas for agent onboarding."""
    return get_bootstrap_response()

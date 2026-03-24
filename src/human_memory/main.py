"""Human Memory — FastAPI application entry point."""

import logging
import time
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from human_memory.config import settings
from human_memory.database import init_database
from human_memory.mcp_server import router as mcp_router
from human_memory.routers import auth, dashboard, memory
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Application startup and shutdown."""
    log.info("starting_human_memory", version="0.1.0")

    # Generate RS256 keys if not present
    generate_rsa_keypair(settings.JWT_PRIVATE_KEY_PATH, settings.JWT_PUBLIC_KEY_PATH)
    log.info("keys_ready", path=settings.JWT_PRIVATE_KEY_PATH)

    # Initialize database
    init_database()
    log.info("database_ready", path=settings.DATABASE_PATH)

    yield

    log.info("shutting_down")


app = FastAPI(
    title="Human Memory",
    description="Human-owned persistent state for AI agents",
    version="0.1.0",
    lifespan=lifespan,
)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Include routers
app.include_router(memory.router)
app.include_router(auth.router)
app.include_router(dashboard.router)

# MCP tool server (JSON-RPC 2.0 at /mcp)
app.include_router(mcp_router)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log every request with method, path, status, and latency."""
    start = time.monotonic()
    response = await call_next(request)
    elapsed_ms = (time.monotonic() - start) * 1000

    log.info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        latency_ms=round(elapsed_ms, 1),
    )
    return response


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "ok", "version": "0.1.0"}


@app.get("/bootstrap")
async def bootstrap_prompt():
    """Return the bootstrap prompt as plain text."""
    prompt = f"""You have access to Human Memory — a human-owned persistent workspace that survives across sessions and agents.

Use the token provided in your configuration to call the Human Memory API:

- POST {settings.BASE_URL}/memory/briefing  — get a structured summary of what's in memory (start here)
- POST {settings.BASE_URL}/memory/store     — store a JSON document at a key
- POST {settings.BASE_URL}/memory/retrieve  — retrieve a document by exact key
- POST {settings.BASE_URL}/memory/list      — list keys by prefix (metadata only, not values)
- POST {settings.BASE_URL}/memory/search    — full-text search across your memories (requires memory:search scope)

All requests require Authorization: Bearer <your-token>.

Always use keys in this exact format:
{{category}}/{{project-or-workflow}}/{{artifact}}
Examples:
- travel/miami-2026/plan
- research/paper-v3/draft
- workflow/abc123/index   ← manifest pointing to other steps

First move: call POST {settings.BASE_URL}/memory/briefing to see what is already stored and orient yourself.

If you do not have a token, ask the human to create a Personal Access Token from their Human Memory dashboard at {settings.BASE_URL}/dashboard"""

    return {"prompt": prompt}

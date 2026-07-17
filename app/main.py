"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.agent.readiness import AGENT_READY
from app.agent.runs import registry
from app.agent.service import reconcile_orphaned_runs
from app.api.routes import router
from app.api.dashboard_routes import dashboard_router
from app.api.agent_routes import agent_router
from app.api.agent_dashboard_routes import agent_dashboard_router
from app.config import get_settings
from app.database.connection import create_tables
from app.templates_config import templates  # noqa: F401 - exported for other modules

settings = get_settings()

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper()),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Static file paths
BASE_DIR = Path(__file__).resolve().parent


# AGENT_READY lives in app.agent.readiness so the agent endpoints can read the
# boot-gate verdict without importing app.main (which would be circular). It is
# written here at startup and read by `require_agent_ready`.


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown."""
    # Startup
    logger.info("Starting FNOL Processing Application")
    create_tables()
    logger.info("Database tables created/verified")

    # An in-process agent run cannot survive a restart; any investigation still
    # marked non-terminal from a previous process is a zombie. Mark it errored so
    # the dashboard never shows a run frozen at "running" forever.
    reconciled = reconcile_orphaned_runs()
    if reconciled:
        logger.warning("Reconciled %s orphaned investigation(s) to error", reconciled)

    # Agent blast-radius gate (roadmap A1). We attempt a real write on the
    # agent's role and require the database to refuse it. Configuration is not
    # proof -- ADR-0007 documents a lockdown flag that was configured, was
    # documented, and silently did nothing.
    if settings.agent_verify_readonly_on_startup:
        from app.agent.db import check_agent_readonly

        ok, detail = check_agent_readonly()
        AGENT_READY.update(ok=ok, detail=detail)
        if ok:
            logger.info("Agent read-only control verified: %s", detail)
        else:
            logger.critical(
                "AGENT DISABLED - read-only control NOT verified: %s. "
                "Run `python -m app.agent.provision`.",
                detail,
            )
    else:
        AGENT_READY.update(
            ok=False, detail="AGENT_VERIFY_READONLY_ON_STARTUP=false; agent refuses to run unverified"
        )
        logger.warning("Agent read-only verification disabled; agent endpoints will refuse.")

    yield
    # Shutdown: kill every live investigation and wait for each to write its
    # terminal "killed" row before the loop tears down (cancel_all does both).
    logger.info("Shutting down FNOL Processing Application")
    await registry.cancel_all()


app = FastAPI(
    title="FNOL Processing API",
    description="API for analyzing First Notice of Loss documents and determining if they require human review.",
    version="0.1.0",
    lifespan=lifespan,
)

# Mount static files
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# Include routers
app.include_router(router, prefix="/api/v1")
app.include_router(dashboard_router, prefix="/dashboard", tags=["dashboard"])
# Track 2 — the investigation agent's JSON API and dashboard.
app.include_router(agent_router, prefix="/api/v1", tags=["investigations"])
app.include_router(
    agent_dashboard_router, prefix="/dashboard", tags=["investigations"]
)


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": "FNOL Processing API",
        "version": "0.1.0",
        "docs": "/docs",
        "health": "/api/v1/health",
        "dashboard": "/dashboard",
    }

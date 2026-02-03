"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.api.dashboard_routes import dashboard_router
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup and shutdown."""
    # Startup
    logger.info("Starting FNOL Processing Application")
    create_tables()
    logger.info("Database tables created/verified")
    yield
    # Shutdown
    logger.info("Shutting down FNOL Processing Application")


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

"""The agent's database connection — a separate engine on a separate credential.

This deliberately parallels `app/database/connection.py` rather than importing
from it. The two must never share an engine or a pool: the application's session
can write, and the agent's physically cannot. Reaching for `SessionLocal` from
inside `app/agent/` would silently hand the agent the application's superuser
and dissolve the blast-radius control (roadmap A1) without any test noticing.

Sessions here are short-lived and per-tool-call. `psycopg2` is synchronous, so
tool handlers are sync and the agent loop dispatches them with
`asyncio.to_thread(...)` — a `Session` is never shared across threads.
"""

import logging
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.agent.provision import verify_readonly
from app.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()

# Small pool: investigations are rare and each tool call is a short read.
agent_engine = create_engine(
    settings.agent_database_url_resolved,
    pool_pre_ping=True,
    pool_size=2,
    max_overflow=3,
)

AgentSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=agent_engine)


def get_agent_db() -> Generator[Session, None, None]:
    """A read-only session for agent tool handlers."""
    db = AgentSessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_agent_readonly() -> tuple[bool, str]:
    """Boot gate: is the agent's blast-radius control actually in effect?

    Called from the app lifespan. If this returns False the agent endpoints
    refuse to serve (503) — the agent does not run unless the control that
    bounds it has been proven present, on this database, on this boot.

    ADR-0007 is the reason this exists rather than being assumed: a documented
    lockdown flag silently did nothing, and only an attempt to violate it
    revealed that. Configuration is not proof.
    """
    try:
        return verify_readonly(agent_engine)
    except Exception as exc:  # noqa: BLE001 - cannot connect is also "not safe"
        return False, f"could not verify read-only role: {exc}"

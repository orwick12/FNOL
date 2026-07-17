"""Application configuration management."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # API Keys
    anthropic_api_key: str

    # Database
    database_url: str

    # Application
    log_level: str = "INFO"
    debug: bool = False

    # LLM Settings
    llm_model: str = "claude-haiku-4-5"
    llm_max_tokens: int = 4096

    # Review Thresholds
    high_value_claim_threshold: float = 10000.00
    confidence_threshold: float = 0.85

    # Guardrails Settings
    guardrails_config_path: str = "config/guardrails.yaml"
    escalation_confidence_threshold: float = 0.7

    # ---------------------------------------------------------------------
    # Investigation agent (track 2). See docs/adr/0008.
    # ---------------------------------------------------------------------

    # The agent's own database credential. This is the real blast-radius
    # control (roadmap A1): a Postgres role holding only column-level SELECT
    # grants. "We didn't give it a write tool" is an absence, not a control;
    # a role that physically cannot write is evidence. Provision with
    # `python -m app.agent.provision`.
    agent_database_url: Optional[str] = None
    agent_db_role: str = "fnol_agent_ro"
    agent_db_password: str = "agent_ro_local_only"

    # Refuse to serve the agent unless its read-only control is proven at boot.
    # The check attempts a real UPDATE on the agent role and expects to be
    # refused. If it is NOT refused, agent endpoints return 503. A control you
    # configured but never tried to violate is a control you are assuming --
    # see docs/adr/0007, where the documented flag silently did nothing.
    agent_verify_readonly_on_startup: bool = True

    # Pinned to a DATED SNAPSHOT, not an alias -- roadmap P4.
    # Worth knowing: this is only possible because the agent runs on Haiku.
    # Opus 4.8 and Sonnet 5 have no dated snapshot; their IDs are complete as
    # issued, so P4's "pin the dated snapshot" cannot be satisfied for them.
    # Choosing Haiku on cost grounds is what makes this line honest.
    agent_model: str = "claude-haiku-4-5-20251001"

    # Optional separate API key for the agent. Falls back to the shared key
    # with a startup warning. A gesture at credential separation -- the DB role
    # above is the control that actually matters.
    agent_anthropic_api_key: Optional[str] = None

    @property
    def agent_database_url_resolved(self) -> str:
        """The agent's DB URL, derived from `database_url` if not set explicitly.

        Swaps in the read-only role's credentials while keeping host/port/db, so
        a developer who only sets DATABASE_URL still gets a genuinely separate,
        genuinely read-only connection rather than silently reusing the app's
        superuser.
        """
        if self.agent_database_url:
            return self.agent_database_url

        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(self.database_url)
        host = parts.hostname or "localhost"
        netloc = f"{self.agent_db_role}:{self.agent_db_password}@{host}"
        if parts.port:
            netloc += f":{parts.port}"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))

    @property
    def guardrails_config_file(self) -> Path:
        """Get the absolute path to guardrails config file."""
        config_path = Path(self.guardrails_config_path)
        if config_path.is_absolute():
            return config_path
        # Relative to project root
        return Path(__file__).parent.parent / config_path


@lru_cache
def get_settings() -> Settings:
    """Get cached application settings."""
    return Settings()

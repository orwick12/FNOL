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

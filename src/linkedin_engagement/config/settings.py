"""Configuration management for LinkedIn Engagement Automation.

Loads settings from environment variables (.env file) with validation.
All settings have sensible defaults for local development.
"""

import hashlib
import json
import logging
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def account_session_key(email: str) -> str:
    """Map an email to a stable, deterministic session key.

    The key is a short hex string derived from the email.  It is used
    consistently for both storage_state file naming and persistent
    profile directory naming, ensuring one account maps to exactly
    one set of session artifacts.

    Args:
        email: The LinkedIn account email.

    Returns:
        A 16-character hex string unique (enough) to the email.
    """
    return hashlib.sha256(email.lower().encode()).hexdigest()[:16]


_logger = logging.getLogger(__name__)


def mask_email(email: str) -> str:
    """Mask email for logging privacy."""
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 3:
        return f"***@{domain}"
    return f"{local[:3]}***@{domain}"


def load_storage_state(email: str) -> Optional[dict]:
    """Load saved storage state for the given email."""
    session_file = get_settings().session_file_for_email(email)
    if session_file.exists():
        _logger.info("Found existing session for %s at %s", mask_email(email), session_file)
        with open(session_file) as f:
            return json.load(f)
    _logger.info("No saved session found for %s", mask_email(email))
    return None


class Settings(BaseSettings):
    """Application settings loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LinkedIn credentials for automated login
    linkedin_email: str = Field(default="", description="LinkedIn login email")
    linkedin_password: str = Field(default="", description="LinkedIn login password")

    # Logging configuration
    log_level: str = Field(
        default="DEBUG",
        description="Python logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)",
    )

    # Browser settings
    headless: bool = Field(default=False, description="Run browser in headless mode")
    navigation_timeout_ms: int = Field(
        default=60000, description="Page navigation timeout in milliseconds"
    )
    login_wait_timeout_ms: int = Field(
        default=120000, description="Max wait time for login completion in milliseconds"
    )

    # Login behavior
    allow_manual_login_fallback: bool = Field(
        default=True,
        description="Allow manual login in browser if automated login fails",
    )

    # --- Session mode ---
    # "persistent" (default): uses launch_persistent_context with a real profile dir.
    #   Best for local dev — avoids repeated captcha/challenge because the browser
    #   profile (cookies, localStorage, fingerprint) is reused across runs.
    # "storage_state": uses browser.new_context(storage_state=...).
    #   Fallback mode; session is loaded from a JSON file per account.
    session_mode: Literal["persistent", "storage_state"] = Field(
        default="persistent",
        description="Session persistence mode: 'persistent' (profile dir) or 'storage_state' (JSON file)",
    )

    # Paths (relative to project root)
    auth_storage_dir: str = Field(
        default=".auth",
        description="Directory for account-specific session states and profiles",
    )

    # LinkedIn URLs
    linkedin_login_url: str = Field(
        default="https://www.linkedin.com/login",
        description="LinkedIn login page URL",
    )
    linkedin_feed_url: str = Field(
        default="https://www.linkedin.com/feed/",
        description="LinkedIn feed URL (used to verify login)",
    )

    # --- Engagement behavior ---
    like_count: int = Field(
        default=1,
        description="Number of feed posts to like per run",
        ge=0,
    )

    # --- Comment generation ---
    comment_generation_mode: Literal["local", "llm"] = Field(
        default="local",
        description="Comment generation strategy: 'local' (rule-based) or 'llm' (OpenAI-compatible API)",
    )
    comment_count: int = Field(
        default=2,
        description="Number of posts to draft comments for per run",
        ge=1,
    )

    # --- LLM configuration ---
    llm_base_url: str = Field(
        default="",
        description="OpenAI-compatible API base URL",
    )
    llm_api_key: str = Field(
        default="",
        description="API key for the LLM provider",
    )
    llm_model: str = Field(
        default="",
        description="Model name for the LLM provider",
    )

    # --- Resolved paths ---

    @property
    def auth_storage_path(self) -> Path:
        """Resolved absolute path to auth storage directory."""
        return Path(self.auth_storage_dir).resolve()

    def session_file_for_email(self, email: str) -> Path:
        """Get session file path for a given email.

        The filename is derived from the email via :func:`account_session_key`
        so that the same email always maps to the same file.
        """
        return self.auth_storage_path / f"{account_session_key(email)}.json"

    def persistent_profile_dir_for_email(self, email: str) -> Path:
        """Get persistent profile directory for a given email.

        Returns an account-scoped path under the auth storage root:
          .auth/persistent_profiles/<account_key>/

        This ensures each LinkedIn account has its own isolated browser profile.
        """
        return self.auth_storage_path / "persistent_profiles" / account_session_key(email)

    def has_credentials(self) -> bool:
        """Check if both email and password are configured."""
        return bool(self.linkedin_email and self.linkedin_password)


# Global settings instance
settings = Settings()


def get_settings() -> Settings:
    """Get the global settings instance (for dependency injection)."""
    return settings

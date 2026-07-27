"""Test configuration loading and validation."""

import os
from pathlib import Path

import pytest

from linkedin_engagement.config import Settings


def test_settings_defaults():
    """Test that settings have sensible defaults."""
    # Clear env vars and .env file loading to test defaults
    import os
    env_vars = [
        "LINKEDIN_EMAIL",
        "LINKEDIN_PASSWORD",
        "HEADLESS",
        "NAVIGATION_TIMEOUT_MS",
        "LOGIN_WAIT_TIMEOUT_MS",
        "ALLOW_MANUAL_LOGIN_FALLBACK",
        "AUTH_STORAGE_DIR",
        "LINKEDIN_LOGIN_URL",
        "LINKEDIN_FEED_URL",
    ]
    for var in env_vars:
        if var in os.environ:
            del os.environ[var]

    # Use _env_file=None to prevent loading .env
    settings = Settings(_env_file=None)

    assert settings.linkedin_email == ""
    assert settings.linkedin_password == ""
    assert settings.headless is False
    assert settings.navigation_timeout_ms == 60000
    assert settings.login_wait_timeout_ms == 120000
    assert settings.allow_manual_login_fallback is True
    assert settings.auth_storage_dir == ".auth"
    assert settings.linkedin_login_url == "https://www.linkedin.com/login"
    assert settings.linkedin_feed_url == "https://www.linkedin.com/feed/"


def test_settings_from_env(monkeypatch):
    """Test settings loaded from environment variables."""
    monkeypatch.setenv("LINKEDIN_EMAIL", "test@example.com")
    monkeypatch.setenv("LINKEDIN_PASSWORD", "secret123")
    monkeypatch.setenv("HEADLESS", "true")
    monkeypatch.setenv("NAVIGATION_TIMEOUT_MS", "30000")
    monkeypatch.setenv("LOGIN_WAIT_TIMEOUT_MS", "60000")
    monkeypatch.setenv("ALLOW_MANUAL_LOGIN_FALLBACK", "false")
    monkeypatch.setenv("AUTH_STORAGE_DIR", "/custom/auth")
    monkeypatch.setenv("LINKEDIN_LOGIN_URL", "https://custom.linkedin.com/login")
    monkeypatch.setenv("LINKEDIN_FEED_URL", "https://custom.linkedin.com/feed/")

    settings = Settings()

    assert settings.linkedin_email == "test@example.com"
    assert settings.linkedin_password == "secret123"
    assert settings.headless is True
    assert settings.navigation_timeout_ms == 30000
    assert settings.login_wait_timeout_ms == 60000
    assert settings.allow_manual_login_fallback is False
    assert settings.auth_storage_dir == "/custom/auth"
    assert settings.linkedin_login_url == "https://custom.linkedin.com/login"
    assert settings.linkedin_feed_url == "https://custom.linkedin.com/feed/"


def test_has_credentials():
    """Test credentials check."""
    settings = Settings(_env_file=None)
    assert settings.has_credentials() is False

    settings.linkedin_email = "test@example.com"
    assert settings.has_credentials() is False

    settings.linkedin_password = "secret"
    assert settings.has_credentials() is True


def test_auth_storage_path_resolution():
    """Test auth storage path is resolved correctly."""
    settings = Settings(auth_storage_dir=".auth", _env_file=None)
    path = settings.auth_storage_path
    assert path.is_absolute()
    assert path.name == ".auth"

    # Test with custom path
    settings2 = Settings(auth_storage_dir="/custom/path/auth", _env_file=None)
    assert settings2.auth_storage_path == Path("/custom/path/auth").resolve()


def test_session_file_for_email():
    """Test session file path generation for email."""
    settings = Settings(auth_storage_dir=".auth", _env_file=None)

    # Test basic email
    file_path = settings.session_file_for_email("test@example.com")
    assert file_path.parent.name == ".auth"
    assert file_path.suffix == ".json"
    # Filename should be 16-char hash
    assert len(file_path.stem) == 16

    # Same email should produce same hash
    file_path2 = settings.session_file_for_email("test@example.com")
    assert file_path == file_path2

    # Different emails produce different hashes
    file_path3 = settings.session_file_for_email("other@example.com")
    assert file_path != file_path3

    # Case insensitive
    file_path4 = settings.session_file_for_email("TEST@EXAMPLE.COM")
    assert file_path == file_path4


def test_settings_llm_fields_default(monkeypatch):
    for var in ["LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"]:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.llm_base_url == ""
    assert settings.llm_api_key == ""
    assert settings.llm_model == ""


def test_settings_llm_fields_from_env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "https://api.openai.com/v1")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-key")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.llm_base_url == "https://api.openai.com/v1"
    assert settings.llm_api_key == "sk-test-key"
    assert settings.llm_model == "gpt-4o-mini"


def test_settings_comment_generation_mode_local_default(monkeypatch):
    monkeypatch.delenv("COMMENT_GENERATION_MODE", raising=False)
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.comment_generation_mode == "local"


def test_settings_comment_generation_mode_llm(monkeypatch):
    monkeypatch.setenv("COMMENT_GENERATION_MODE", "llm")
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.comment_generation_mode == "llm"


def test_settings_log_level_default(monkeypatch):
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.log_level == "DEBUG"


def test_settings_log_level_from_env(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.log_level == "WARNING"
"""Test authentication session path logic."""

import hashlib
from pathlib import Path

import pytest

from linkedin_engagement.config import Settings


def test_session_file_hash_consistency():
    """Test that session file hash is deterministic."""
    settings = Settings(auth_storage_dir=".auth", _env_file=None)

    email = "test@example.com"
    expected_hash = hashlib.sha256(email.lower().encode()).hexdigest()[:16]

    file_path = settings.session_file_for_email(email)
    assert file_path.stem == expected_hash


def test_session_file_for_different_emails():
    """Test different emails get different session files."""
    settings = Settings(auth_storage_dir=".auth", _env_file=None)

    emails = [
        "user1@example.com",
        "user2@example.com",
        "user1@other.com",
        "USER1@EXAMPLE.COM",  # case variation
    ]

    paths = [settings.session_file_for_email(e) for e in emails]

    # First and last should be same (case insensitive)
    assert paths[0] == paths[3]
    # Others should be different
    assert len(set(paths)) == 3


def test_session_file_path_structure():
    """Test session file path has expected structure."""
    settings = Settings(auth_storage_dir="/custom/auth", _env_file=None)

    file_path = settings.session_file_for_email("test@example.com")

    assert file_path.parent == Path("/custom/auth").resolve()
    assert file_path.suffix == ".json"
    assert len(file_path.stem) == 16  # SHA256 truncated to 16 chars


def test_get_settings_singleton():
    """Test get_settings returns same instance."""
    from linkedin_engagement.config import get_settings, Settings

    # Clear any cached settings
    Settings.__new__(Settings)
    s1 = get_settings()
    s2 = get_settings()

    assert s1 is s2  # Same instance
"""Tests for config module."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from src.config import Settings


def test_config_loads_from_env():
    s = Settings(
        VAULT_PATH="/custom/vault",
    )
    assert s.VAULT_PATH == "/custom/vault"


def test_config_loads_from_dotenv():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("VAULT_PATH=/dotenv/vault\n")
        f.flush()
        path = f.name

    try:
        s = Settings(_env_file=path)
        assert s.VAULT_PATH == "/dotenv/vault"
    finally:
        os.unlink(path)


def test_freellm_defaults():
    """When no .env is present, FreeLLM settings have sensible defaults."""
    with patch.dict(os.environ, {}, clear=True):
        s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.FREELLM_BASE_URL == "http://192.168.1.42:3001/v1"
    assert s.FREELLM_MODEL == "auto"
    assert s.FREELLM_FALLBACK_MODELS == ""


def test_freellm_from_env():
    """FreeLLM settings are overridable via environment / .env."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
        f.write("FREELLM_BASE_URL=http://192.168.1.99:3001/v1\n")
        f.write("FREELLM_MODEL=fusion\n")
        f.flush()
        path = f.name
    try:
        with patch.dict(os.environ, {}, clear=True):
            s = Settings(_env_file=path)  # type: ignore[call-arg]
        assert s.FREELLM_BASE_URL == "http://192.168.1.99:3001/v1"
        assert s.FREELLM_MODEL == "fusion"
    finally:
        Path(path).unlink()


def test_no_anthropic_key():
    with patch.dict(os.environ, {}, clear=True):
        s = Settings(_env_file=None)
        assert not hasattr(s, "ANTHROPIC_API_KEY") or s.ANTHROPIC_API_KEY == ""

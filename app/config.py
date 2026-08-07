from __future__ import annotations

import os

from dotenv import load_dotenv

OPENAI_API_KEY_PLACEHOLDER = "YOUR_OPENAI_API_KEY_HERE"
OPENAI_API_KEY_MESSAGE = "OPENAI_API_KEY is not configured.\nEdit .env and set OPENAI_API_KEY."

_loaded = False


def load_config() -> None:
    """Load local .env values without overriding real environment variables."""
    global _loaded
    if not _loaded:
        load_dotenv(override=False)
        _loaded = True


def env(name: str, default: str | None = None) -> str | None:
    load_config()
    return os.getenv(name, default)


def openai_api_key_configured() -> bool:
    value = (env("OPENAI_API_KEY") or "").strip()
    return bool(value and value != OPENAI_API_KEY_PLACEHOLDER)

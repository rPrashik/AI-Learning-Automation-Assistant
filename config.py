"""Local environment configuration."""

import os
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().with_name(".env")
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def load_config() -> None:
    """Load local defaults while preserving existing environment variables."""
    load_dotenv(ENV_FILE, override=False)


def get_google_api_key() -> str | None:
    """Return the configured Gemini Developer API key."""
    return os.getenv("GOOGLE_API_KEY", "").strip() or None


def get_gemini_model() -> str:
    """Return the configured Gemini model or the Flash default."""
    return os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL


def get_configuration_value(name: str, default: str = "") -> str:
    """Read a local environment setting or a top-level Streamlit Secret."""
    value = os.getenv(name, "").strip()
    if value:
        return value
    try:
        import streamlit as st

        value = st.secrets.get(name, default)
    except Exception:
        # Streamlit Secrets are unavailable during ordinary local module imports.
        return default
    return str(value).strip() if value is not None else default



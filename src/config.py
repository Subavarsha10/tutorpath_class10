"""Central configuration: secrets lookup that works locally and on Streamlit Cloud."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]

load_dotenv(PROJECT_ROOT / ".env")

# Primary model first; the next one is used automatically if the first fails
# (for example if a model is retired or rate limited).
DEFAULT_MODELS = ["openai/gpt-oss-20b", "llama-3.3-70b-versatile"]

SUPPORTED_GRADES = ["10"]
DEFAULT_GRADE = "10"


def get_secret(name, default=None):
    """Read a setting from environment variables, then Streamlit secrets."""

    value = os.getenv(name)

    if value:
        return value

    try:
        import streamlit as st

        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass

    return default


def get_model_names():
    custom = get_secret("GROQ_MODEL")

    if custom:
        return [custom] + [m for m in DEFAULT_MODELS if m != custom]

    return list(DEFAULT_MODELS)

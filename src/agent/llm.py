"""LLM layer: the one place that builds the chat model, with an automatic fallback model."""

import os

from dotenv import find_dotenv, load_dotenv
from langchain.chat_models import init_chat_model


def require_api_key() -> None:
    """Load .env (from the current folder upward) and fail clearly if the key is missing."""
    load_dotenv(find_dotenv(usecwd=True))
    if not os.getenv("GOOGLE_API_KEY"):
        raise RuntimeError(
            "GOOGLE_API_KEY is missing: add it to .env (never commit it)"
        )


def make_model(cfg: dict, model: str):
    """One chat model from the config (provider, timeout, retries)."""
    require_api_key()
    return init_chat_model(
        model,
        model_provider=cfg["provider"],
        max_retries=cfg["max_retries"],
        timeout=cfg["timeout_seconds"],
    )


def build_llm(cfg: dict):
    """Primary model that automatically switches to the fallback model if it fails."""
    primary = make_model(cfg, cfg["model"])
    return primary.with_fallbacks([make_model(cfg, cfg["fallback_model"])])

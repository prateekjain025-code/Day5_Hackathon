"""LLM access. Uses Claude when ANTHROPIC_API_KEY is set; otherwise returns None and callers
use deterministic extractive fallbacks (clearly labelled mode='extractive-fallback')."""
import os

from src.config import settings


def llm_available() -> bool:
    return bool(settings.anthropic_api_key or os.getenv("ANTHROPIC_API_KEY"))


def get_llm(temperature: float, model: str | None = None):
    if not llm_available():
        return None
    from langchain_anthropic import ChatAnthropic
    return ChatAnthropic(
        model=model or settings.synthesis_model,
        temperature=temperature,
        api_key=settings.anthropic_api_key or os.getenv("ANTHROPIC_API_KEY"),
        max_tokens=1024,
    )


def llm_mode() -> str:
    return "claude" if llm_available() else "extractive-fallback"

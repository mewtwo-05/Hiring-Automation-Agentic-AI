"""Free-tier LLM factory and structured-output helper (Gemini AI Studio + Groq)."""

from typing import Literal, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from pydantic import BaseModel

from app.config import get_settings

Provider = Literal["gemini", "groq"]
SchemaT = TypeVar("SchemaT", bound=BaseModel)

_PLACEHOLDER_PREFIXES = ("your_", "changeme", "replace_")


def _is_configured(key: str) -> bool:
    cleaned = (key or "").strip()
    return bool(cleaned) and not cleaned.lower().startswith(_PLACEHOLDER_PREFIXES)


def get_llm_status() -> dict:
    """Return provider readiness without exposing secret API keys."""
    settings = get_settings()
    return {
        "primary_provider": settings.llm_primary_provider,
        "fallback_provider": settings.llm_fallback_provider,
        "providers": {
            "gemini": {
                "configured": _is_configured(settings.google_api_key),
                "model": settings.gemini_model,
            },
            "groq": {
                "configured": _is_configured(settings.groq_api_key),
                "model": settings.groq_model,
            },
        },
    }


def get_llm(provider: Provider | None = None, temperature: float = 0.2) -> BaseChatModel:
    """Instantiate a LangChain chat model for the requested free provider."""
    settings = get_settings()
    chosen = provider or settings.llm_primary_provider

    if chosen == "gemini":
        if not _is_configured(settings.google_api_key):
            raise ValueError(
                "GOOGLE_API_KEY is not configured. Add your free Google AI Studio key to .env."
            )
        return ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.google_api_key,
            temperature=temperature,
        )

    if chosen == "groq":
        if not _is_configured(settings.groq_api_key):
            raise ValueError(
                "GROQ_API_KEY is not configured. Add your free Groq API key to .env."
            )
        return ChatGroq(
            model=settings.groq_model,
            groq_api_key=settings.groq_api_key,
            temperature=temperature,
        )

    raise ValueError(f"Unsupported LLM provider: {chosen}")


def invoke_structured(
    schema: type[SchemaT],
    system_prompt: str,
    user_prompt: str,
    provider: Provider | None = None,
    temperature: float = 0.2,
) -> tuple[SchemaT, Provider]:
    """Run a prompt returning a validated Pydantic schema, with automatic fallback."""
    settings = get_settings()
    primary = provider or settings.llm_primary_provider
    candidates: list[Provider] = [primary]

    if (
        provider is None
        and settings.llm_fallback_provider != "none"
        and settings.llm_fallback_provider != primary
    ):
        candidates.append(settings.llm_fallback_provider)

    messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
    last_error: Exception | None = None

    for candidate in candidates:
        try:
            llm = get_llm(provider=candidate, temperature=temperature)
            structured_llm = llm.with_structured_output(schema)
            result = structured_llm.invoke(messages)
            return result, candidate
        except Exception as exc:  # noqa: BLE001 - surface combined errors if all fail
            last_error = exc

    raise RuntimeError(f"All configured LLM providers failed: {last_error}") from last_error

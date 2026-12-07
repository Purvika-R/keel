from dataclasses import dataclass
import logging
import os
import time
from typing import Any, Callable, TypeVar

import httpx
from langchain_ollama import ChatOllama, OllamaEmbeddings
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.config import get_settings


logger = logging.getLogger(__name__)
T = TypeVar("T")
TRANSIENT_LLM_ERRORS = (httpx.TransportError, TimeoutError, ConnectionError)


def invoke_with_transient_retries(
    invoke: Callable[[], T],
    *,
    operation: str,
    on_retry: Callable[[int, Exception], None] | None = None,
    max_attempts: int = 3,
) -> T:
    """Retry transient provider transport failures; never retry validation/business errors."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")
    for attempt in range(1, max_attempts + 1):
        try:
            return invoke()
        except TRANSIENT_LLM_ERRORS as exc:
            if attempt >= max_attempts:
                raise
            logger.warning("Transient provider failure during %s (attempt %s/%s): %s", operation, attempt, max_attempts, type(exc).__name__)
            if on_retry:
                on_retry(attempt, exc)
            time.sleep(min(0.5 * (2 ** (attempt - 1)), 2.0))
    raise RuntimeError("LLM retry loop exited unexpectedly")


@dataclass
class ProviderConfig:
    llm_provider: str
    llm_model: str
    llm_base_url: str
    embedding_provider: str
    embedding_model: str


def resolve_provider_config(db_settings: Any | None = None) -> ProviderConfig:
    env = get_settings()
    if db_settings is not None:
        return ProviderConfig(
            llm_provider=db_settings.llm_provider or env.llm_provider,
            llm_model=db_settings.llm_model or env.llm_model,
            llm_base_url=db_settings.llm_base_url or env.llm_base_url,
            embedding_provider=db_settings.embedding_provider or env.embedding_provider,
            embedding_model=db_settings.embedding_model or env.embedding_model,
        )
    return ProviderConfig(
        llm_provider=env.llm_provider,
        llm_model=env.llm_model,
        llm_base_url=env.llm_base_url,
        embedding_provider=env.embedding_provider,
        embedding_model=env.embedding_model,
    )


def get_chat_model(config: ProviderConfig, temperature: float = 0.0, json_mode: bool = False):
    """Instantiate configurable chat model (Ollama local free default, or OpenAI / compatible)."""
    env = get_settings()
    provider = config.llm_provider.lower()

    if provider == "ollama":
        kwargs: dict[str, Any] = {
            "model": config.llm_model,
            "base_url": config.llm_base_url,
            "temperature": temperature,
            "num_ctx": 4096,
        }
        if json_mode:
            kwargs["format"] = "json"
        if "qwen3" in config.llm_model.lower():
            kwargs["reasoning"] = False
        return ChatOllama(**kwargs)

    if provider in {"openai", "openai_compatible"}:
        api_key = env.openai_api_key or os.environ.get("OPENAI_API_KEY", "")
        base_url = env.openai_base_url if provider == "openai" else config.llm_base_url
        if not api_key:
            raise RuntimeError(f"API key required for provider '{provider}'. Configure OPENAI_API_KEY.")
        kwargs = {
            "model": config.llm_model,
            "api_key": api_key,
            "base_url": base_url,
            "temperature": temperature,
        }
        if json_mode:
            kwargs["model_kwargs"] = {"response_format": {"type": "json_object"}}
        return ChatOpenAI(**kwargs)

    raise ValueError(f"Unsupported LLM provider: {config.llm_provider}")


def get_embeddings_client(config: ProviderConfig):
    """Instantiate configurable embeddings client (default: Ollama nomic-embed-text 768d)."""
    env = get_settings()
    provider = config.embedding_provider.lower()

    if provider == "ollama":
        return OllamaEmbeddings(
            model=config.embedding_model,
            base_url=config.llm_base_url,
        )

    if provider in {"openai", "openai_compatible"}:
        api_key = env.openai_api_key or os.environ.get("OPENAI_API_KEY", "")
        base_url = env.openai_base_url if provider == "openai" else config.llm_base_url
        return OpenAIEmbeddings(
            model=config.embedding_model,
            api_key=api_key,
            base_url=base_url,
        )

    raise ValueError(f"Unsupported embedding provider: {config.embedding_provider}")


def check_ollama_health(base_url: str) -> dict[str, Any]:
    """Probe local Ollama daemon and list installed models."""
    try:
        resp = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=3.0)
        resp.raise_for_status()
        models = [m.get("name") for m in resp.json().get("models", [])]
        return {"available": True, "models": models}
    except Exception as exc:
        return {"available": False, "models": [], "error": str(exc)}

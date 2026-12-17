"""Centralized LLM model routing with cloud, vLLM, and Ollama local fallback."""

from __future__ import annotations

import os
from typing import Any, Optional

from langchain.chat_models import init_chat_model

from core.config import settings


def get_chat_model(
    model_name: Optional[str] = None,
    temperature: float = 0.0,
    backend: Optional[str] = None,
    openai_compatible_ollama: bool = False,
    **kwargs: Any,
):
    """Initialize a chat model routed by ``LLM_BACKEND`` (cloud | vllm | ollama).

    Args:
        model_name: Optional model override. Defaults to the backend's `.env` model.
        temperature: Sampling temperature.
        backend: Optional backend override (``cloud``, ``vllm``, or ``ollama``).
        openai_compatible_ollama: When True and backend is ``ollama``, connect via
            Ollama's OpenAI-compatible ``/v1`` endpoint.
    """
    active_backend = (backend or settings.llm_backend).strip().lower()

    if active_backend == "cloud":
        return init_chat_model(
            model=model_name or settings.cloud_model,
            model_provider=settings.cloud_model_provider,
            temperature=temperature,
            **kwargs,
        )

    if active_backend == "vllm":
        return init_chat_model(
            model=model_name or settings.vllm_model,
            model_provider="openai",
            base_url=settings.vllm_base_url,
            api_key=os.getenv("VLLM_API_KEY", "EMPTY"),
            temperature=temperature,
            **kwargs,
        )

    if active_backend == "ollama":
        if openai_compatible_ollama:
            base_v1 = settings.ollama_base_url.rstrip("/") + "/v1"
            return init_chat_model(
                model=model_name or settings.base_model,
                model_provider="openai",
                base_url=base_v1,
                api_key="ollama",
                temperature=temperature,
                **kwargs,
            )

        ollama_kwargs = dict(kwargs)
        if "qwen3" in (model_name or settings.base_model).lower():
            ollama_kwargs.setdefault("reasoning", False)

        return init_chat_model(
            model=model_name or settings.base_model,
            model_provider="ollama",
            base_url=settings.ollama_base_url,
            temperature=temperature,
            **ollama_kwargs,
        )

    raise ValueError(
        f"Unsupported LLM_BACKEND '{active_backend}'. "
        "Expected one of: cloud, vllm, ollama."
    )


def get_structured_model(
    schema: Any,
    model_name: Optional[str] = None,
    temperature: float = 0.0,
    backend: Optional[str] = None,
    **kwargs: Any,
):
    """Return a chat model bound with ``.with_structured_output(schema)``."""
    llm = get_chat_model(
        model_name=model_name,
        temperature=temperature,
        backend=backend,
        **kwargs,
    )
    return llm.with_structured_output(schema)

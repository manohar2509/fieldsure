"""Explicit Vertex model configuration. Authentication is service-account ADC only."""
import os
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from google.adk.models.google_llm import Gemini
from pydantic import PrivateAttr


class MeteredGemini(Gemini):
    """Optional acceptance hook runs before each provider connection attempt."""

    _before_connect: Callable[[bool], None] | None = PrivateAttr(default=None)

    @asynccontextmanager
    async def connect(self, llm_request: Any):
        config = llm_request.live_connect_config.session_resumption
        if self._before_connect is not None:
            self._before_connect(bool(config and config.handle))
        async with super().connect(llm_request) as connection:
            yield connection


def make_live_model(model: str, *, before_connect: Callable[[bool], None] | None = None) -> Gemini:
    if os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("Voice requires service-account ADC; remove API key variables")
    model_class = MeteredGemini if before_connect is not None else Gemini
    result = model_class(model=model, client_kwargs={
        "vertexai": True,
        "project": os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get(
            "GCP_PROJECT", "vaani-field-copilot-2026"),
        "location": os.environ.get("GOOGLE_CLOUD_LOCATION") or os.environ.get(
            "GCP_REGION", "asia-south1"),
    })
    if isinstance(result, MeteredGemini):
        result._before_connect = before_connect
    return result

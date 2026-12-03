"""Explicit Vertex model configuration. Authentication is service-account ADC only."""
import os

from google.adk.models.google_llm import Gemini


def make_live_model(model: str) -> Gemini:
    if os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("Voice requires service-account ADC; remove API key variables")
    return Gemini(model=model, client_kwargs={
        "vertexai": True,
        "project": os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get(
            "GCP_PROJECT", "vaani-field-copilot-2026"),
        "location": os.environ.get("GOOGLE_CLOUD_LOCATION") or os.environ.get(
            "GCP_REGION", "asia-south1"),
    })

from __future__ import annotations

from typing import Any

from google import genai

from app.config import settings


def create_gemini_client(
    api_key: str,
    *,
    timeout_ms: int | None = None,
) -> Any:
    if not api_key:
        raise ValueError("A Gemini API key is required.")

    return genai.Client(
        api_key=api_key,
        http_options={
            "timeout": (
                timeout_ms
                if timeout_ms is not None
                else settings.GEMINI_REQUEST_TIMEOUT_MS
            )
        },
    )

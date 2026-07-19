"""
Shared Gemini client factory.
------------------------------
Every router was creating its own `genai.Client(api_key=...)` with no
timeout, which meant a single slow/retrying API call could hang for
several minutes with no feedback to the user. This factory sets a hard
60-second timeout on every call, so failures surface fast instead of
leaving the dashboard stuck on "Processing…".
"""

from google import genai
from google.genai import types

GEMINI_TIMEOUT_MS = 60_000  # 60 seconds — fail fast instead of hanging


def get_gemini_client(api_key: str) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )

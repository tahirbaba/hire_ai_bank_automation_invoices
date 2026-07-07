"""
Central configuration — loads all secrets/settings from environment
variables (.env file). Nothing sensitive is ever hardcoded here.
"""

import os
from functools import lru_cache


class Settings:
    # Google Gemini API (free tier — used for the vision-fallback extraction path)
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

    # Anthropic / Claude API (kept for later — switch back to this for
    # real client data once we're off the free tier, per our data-privacy commitment)
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

    # QuickBooks Online (Intuit)
    QBO_CLIENT_ID: str = os.getenv("QBO_CLIENT_ID", "")
    QBO_CLIENT_SECRET: str = os.getenv("QBO_CLIENT_SECRET", "")
    QBO_ENVIRONMENT: str = os.getenv("QBO_ENVIRONMENT", "sandbox")  # sandbox | production
    QBO_REDIRECT_URI: str = os.getenv("QBO_REDIRECT_URI", "http://localhost:8000/callback")
    QBO_REALM_ID: str = os.getenv("QBO_REALM_ID", "")

    # These get refreshed at runtime once OAuth flow completes — starting
    # values can come from .env for local testing (e.g. from the Playground)
    QBO_ACCESS_TOKEN: str = os.getenv("QBO_ACCESS_TOKEN", "")
    QBO_REFRESH_TOKEN: str = os.getenv("QBO_REFRESH_TOKEN", "")

    @property
    def qbo_base_url(self) -> str:
        if self.QBO_ENVIRONMENT == "production":
            return "https://quickbooks.api.intuit.com"
        return "https://sandbox-quickbooks.api.intuit.com"


@lru_cache()
def get_settings() -> Settings:
    return Settings()

"""
Central configuration — loads all secrets/settings from environment
variables (.env file). Nothing sensitive is ever hardcoded here.
"""

import os
from functools import lru_cache
from dotenv import load_dotenv

load_dotenv()  # reads the .env file and puts its values into os.environ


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
    # values can come from .env for local testing (e.g. from the Playground).
    # NOTE: refresh_token rotates every time it's used — the running app
    # holds the latest one in memory, but .env's copy will go stale after
    # the first refresh. That's expected for this demo stage.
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

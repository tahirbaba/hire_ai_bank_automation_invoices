"""
Router: /qbo
-------------
Full end-to-end demo endpoint: upload statement -> extract -> categorize
-> push non-duplicate real transactions into QuickBooks sandbox.

This is the endpoint the actual demo walkthrough for the client will use.
"""

import shutil
import tempfile
import os
from typing import List, Dict, Any

from fastapi import APIRouter, UploadFile, File, HTTPException
from app.services.ai_client import get_gemini_client
from dotenv import set_key
from pydantic import BaseModel

from app.config import get_settings
from app.services.extraction import extract_transactions
from app.services.categorization import categorize_transactions
from app.services.qbo_client import QBOClient

router = APIRouter(prefix="/qbo", tags=["qbo-sync"])

ENV_FILE_PATH = ".env"


class SyncPayload(BaseModel):
    transactions: List[Dict[str, Any]]


def persist_new_refresh_token(new_token: str):
    """
    Writes the rotated refresh token back to .env so it survives a server
    restart. Intuit invalidates the old token the moment it issues this
    new one, so without this, restarting the server between syncs breaks
    the connection with 'invalid_grant'.
    """
    try:
        set_key(ENV_FILE_PATH, "QBO_REFRESH_TOKEN", new_token)
    except Exception as e:
        # Don't let a failed write crash the sync itself — just warn loudly
        # so it's visible in the server logs if this ever happens.
        print(f"WARNING: could not persist rotated QBO refresh token to .env: {e}")

# In-memory dedup store for the demo. In production this must be a real
# database table (e.g. a `synced_transactions` table keyed by fingerprint),
# so duplicates are caught even across server restarts / different runs.
_seen_fingerprints = set()


@router.get("/bank-accounts")
async def list_bank_accounts():
    """
    Debug helper: lists the sandbox's real bank account IDs, so we can
    replace the placeholder AccountRef ("35") in qbo_client.py with a
    real one that actually exists in this sandbox company.
    """
    settings = get_settings()
    qbo = QBOClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        refresh_token=settings.QBO_REFRESH_TOKEN,
        realm_id=settings.QBO_REALM_ID,
        base_url=settings.qbo_base_url,
        on_refresh_token_rotated=persist_new_refresh_token,
    )
    try:
        accounts = qbo.list_bank_accounts()
        return {"accounts": accounts}
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/sync")
async def sync_transactions(payload: SyncPayload):
    """
    Fast path: pushes transactions that were ALREADY extracted (Stage 1)
    and categorized (Stage 2) — no re-upload, no re-extraction, no
    re-categorization. This is what cuts the pipeline from ~7 Gemini calls
    down to 2 total (both happening earlier in the flow).
    """
    settings = get_settings()

    missing = [name for name, val in {
        "QBO_CLIENT_ID": settings.QBO_CLIENT_ID,
        "QBO_CLIENT_SECRET": settings.QBO_CLIENT_SECRET,
        "QBO_REFRESH_TOKEN": settings.QBO_REFRESH_TOKEN,
        "QBO_REALM_ID": settings.QBO_REALM_ID,
    }.items() if not val]
    if missing:
        raise HTTPException(
            status_code=500,
            detail=f"Missing required .env values: {', '.join(missing)}"
        )

    qbo = QBOClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        refresh_token=settings.QBO_REFRESH_TOKEN,
        realm_id=settings.QBO_REALM_ID,
        base_url=settings.qbo_base_url,
        on_refresh_token_rotated=persist_new_refresh_token,
    )

    sync_results = []
    for tx in payload.transactions:
        result = qbo.push_transaction(tx, seen_fingerprints=_seen_fingerprints)
        sync_results.append({
            "date": tx.get("date"),
            "description": tx.get("description"),
            "category": tx.get("category"),
            "needs_review": tx.get("needs_review", False),
            **result,
        })

    synced_count = sum(1 for r in sync_results if not r.get("skipped"))
    skipped_count = len(sync_results) - synced_count

    return {
        "synced_to_qbo": synced_count,
        "skipped": skipped_count,
        "details": sync_results,
    }


@router.post("/sync-statement")
async def sync_statement(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported right now.")

    settings = get_settings()

    missing = [name for name, val in {
        "GEMINI_API_KEY": settings.GEMINI_API_KEY,
        "QBO_CLIENT_ID": settings.QBO_CLIENT_ID,
        "QBO_CLIENT_SECRET": settings.QBO_CLIENT_SECRET,
        "QBO_REFRESH_TOKEN": settings.QBO_REFRESH_TOKEN,
        "QBO_REALM_ID": settings.QBO_REALM_ID,
    }.items() if not val]
    if missing:
        raise HTTPException(
            status_code=500,
            detail=f"Missing required .env values: {', '.join(missing)}"
        )

    gemini_client = get_gemini_client(settings.GEMINI_API_KEY)
    qbo = QBOClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        refresh_token=settings.QBO_REFRESH_TOKEN,
        realm_id=settings.QBO_REALM_ID,
        base_url=settings.qbo_base_url,
        on_refresh_token_rotated=persist_new_refresh_token,
    )

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        extraction_result = extract_transactions(tmp_path, gemini_client=gemini_client)

        # Use QBO's REAL account names for categorization — this is what
        # fixes the earlier issue where our own category labels (e.g.
        # "Salaries & Payroll") didn't match anything in QBO and silently
        # fell back to a generic account, losing the categorization detail.
        real_accounts = qbo.get_income_expense_account_names()
        categorized = categorize_transactions(
            extraction_result["transactions"],
            gemini_client=gemini_client,
            chart_of_accounts=real_accounts if real_accounts else None,
        )

        sync_results = []
        for tx in categorized:
            result = qbo.push_transaction(tx, seen_fingerprints=_seen_fingerprints)
            sync_results.append({
                "date": tx["date"],
                "description": tx["description"],
                "category": tx.get("category"),
                "needs_review": tx.get("needs_review", False),
                **result,
            })

        synced_count = sum(1 for r in sync_results if not r.get("skipped"))
        skipped_count = len(sync_results) - synced_count

        return {
            "filename": file.filename,
            "extraction_method": extraction_result["method"],
            "synced_to_qbo": synced_count,
            "skipped": skipped_count,
            "details": sync_results,
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        # QBO API errors (auth, validation, etc.) surface here — always
        # return something readable rather than a bare 500.
        raise HTTPException(status_code=502, detail=f"QuickBooks sync failed: {str(e)}")
    finally:
        os.remove(tmp_path)

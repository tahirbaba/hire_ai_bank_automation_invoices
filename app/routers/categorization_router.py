"""
Router: /categorization
------------------------
Full pipeline endpoint: upload statement -> extract -> categorize.
This is the realistic end-to-end flow the demo will show the client.
"""

import shutil
import tempfile
import os
from typing import List, Dict, Any

from fastapi import APIRouter, UploadFile, File, HTTPException
from app.services.ai_client import get_gemini_client
from pydantic import BaseModel

from app.config import get_settings
from app.services.extraction import extract_transactions
from app.services.categorization import categorize_transactions
from app.services.qbo_client import QBOClient

router = APIRouter(prefix="/categorization", tags=["categorization"])


class TransactionsPayload(BaseModel):
    transactions: List[Dict[str, Any]]


@router.post("/categorize")
async def categorize(payload: TransactionsPayload):
    """
    Fast path: categorizes transactions that were ALREADY extracted in
    Stage 1 — no re-upload, no re-extraction. This is what the dashboard
    calls now, instead of re-uploading the PDF and running Gemini vision
    a second time.

    Also tries to categorize against the client's REAL QuickBooks chart of
    accounts (one lightweight QBO API call, not a Gemini call) so the
    QuickBooks sync stage doesn't need to re-categorize either.
    """
    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not set in .env")

    gemini_client = get_gemini_client(settings.GEMINI_API_KEY)

    chart_of_accounts = None
    if all([settings.QBO_CLIENT_ID, settings.QBO_CLIENT_SECRET, settings.QBO_REFRESH_TOKEN, settings.QBO_REALM_ID]):
        try:
            qbo = QBOClient(
                client_id=settings.QBO_CLIENT_ID,
                client_secret=settings.QBO_CLIENT_SECRET,
                refresh_token=settings.QBO_REFRESH_TOKEN,
                realm_id=settings.QBO_REALM_ID,
                base_url=settings.qbo_base_url,
            )
            real_accounts = qbo.get_income_expense_account_names()
            if real_accounts:
                chart_of_accounts = real_accounts
        except Exception:
            pass  # QBO not reachable yet — fall back to the default chart of accounts

    categorized = categorize_transactions(
        payload.transactions, gemini_client=gemini_client, chart_of_accounts=chart_of_accounts
    )
    needs_review_count = sum(1 for t in categorized if t["needs_review"])

    return {
        "transaction_count": len(categorized),
        "needs_review_count": needs_review_count,
        "transactions": categorized,
    }


@router.post("/process-statement")
async def process_statement(file: UploadFile = File(...)):
    """
    Accepts a bank statement PDF, extracts transactions, then categorizes
    each one against the chart of accounts. Returns everything with a
    needs_review flag on low-confidence items.
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported right now.")

    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY is not set in .env — categorization needs it even "
                   "when extraction itself doesn't (table-extraction path is free)."
        )

    gemini_client = get_gemini_client(settings.GEMINI_API_KEY)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        extraction_result = extract_transactions(tmp_path, gemini_client=gemini_client)
        transactions = extraction_result["transactions"]

        categorized = categorize_transactions(transactions, gemini_client=gemini_client)

        needs_review_count = sum(1 for t in categorized if t["needs_review"])

        return {
            "filename": file.filename,
            "extraction_method": extraction_result["method"],
            "transaction_count": len(categorized),
            "needs_review_count": needs_review_count,
            "transactions": categorized,
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    finally:
        os.remove(tmp_path)

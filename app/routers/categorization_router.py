"""
Router: /categorization
------------------------
Full pipeline endpoint: upload statement -> extract -> categorize.
This is the realistic end-to-end flow the demo will show Dr. Zardova.
"""

import shutil
import tempfile
import os

from fastapi import APIRouter, UploadFile, File, HTTPException
from google import genai

from app.config import get_settings
from app.services.extraction import extract_transactions
from app.services.categorization import categorize_transactions

router = APIRouter(prefix="/categorization", tags=["categorization"])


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

    gemini_client = genai.Client(api_key=settings.GEMINI_API_KEY)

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

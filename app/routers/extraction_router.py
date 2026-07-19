"""
Router: /extraction
--------------------
Exposes the extraction module as an actual API endpoint — this is what
the demo dashboard (and eventually Karima's real workflow) will call
when a bank statement is uploaded.
"""

import shutil
import tempfile
import os

from fastapi import APIRouter, UploadFile, File, HTTPException
from app.services.ai_client import get_gemini_client

from app.config import get_settings
from app.services.extraction import extract_transactions

router = APIRouter(prefix="/extraction", tags=["extraction"])


@router.post("/upload-statement")
async def upload_statement(file: UploadFile = File(...)):
    """
    Accepts a bank statement PDF, runs it through the extraction
    pipeline (table-extraction first, Claude vision fallback if needed),
    and returns clean transaction JSON.
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported right now.")

    settings = get_settings()

    # Save the upload to a temp file — pdfplumber/Claude both need a real path
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        gemini_client = None
        if settings.GEMINI_API_KEY:
            gemini_client = get_gemini_client(settings.GEMINI_API_KEY)

        result = extract_transactions(tmp_path, gemini_client=gemini_client)
        return {
            "filename": file.filename,
            "method_used": result["method"],
            "transaction_count": len(result["transactions"]),
            "transactions": result["transactions"],
        }
    except ValueError as e:
        # Raised when table extraction found nothing AND no API key was set
        raise HTTPException(status_code=422, detail=str(e))
    finally:
        os.remove(tmp_path)  # never leave uploaded financial data lying on disk

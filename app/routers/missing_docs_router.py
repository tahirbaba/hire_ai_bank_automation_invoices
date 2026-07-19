"""
Router: /missing-docs
-----------------------
Full pipeline endpoint: upload statement -> extract -> categorize ->
identify which transactions need a supporting document -> draft
follow-up emails for anything missing.

This does NOT send emails — it returns drafts for review. Sending is a
separate, explicit step (Phase 4b: wire this into Gmail/SMTP once we're
confident the drafts look right).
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
from app.services.missing_docs import identify_missing_documents, build_missing_doc_email

router = APIRouter(prefix="/missing-docs", tags=["missing-docs"])


class MissingDocsPayload(BaseModel):
    transactions: List[Dict[str, Any]]
    client_name: str = "there"


def _build_response(filename_or_none, categorized, client_name):
    tagged = identify_missing_documents(categorized, received_documents=set())

    missing_items = [t for t in tagged if t["needs_document"] and not t["document_received"]]
    drafts = [
        {
            "date": t["date"],
            "description": t["description"],
            "amount": t["debit"],
            "category": t["category"],
            "email_draft": build_missing_doc_email(t, client_name=client_name),
        }
        for t in missing_items
    ]

    return {
        "filename": filename_or_none,
        "total_transactions": len(tagged),
        "documents_needed": sum(1 for t in tagged if t["needs_document"]),
        "documents_missing": len(missing_items),
        "follow_up_drafts": drafts,
        "all_transactions": tagged,
    }


@router.post("/check")
async def check_transactions(payload: MissingDocsPayload):
    """
    Fast path: checks transactions that were ALREADY extracted (Stage 1)
    and categorized (Stage 2) — no re-upload, no re-extraction, no
    re-categorization, no extra Gemini calls at all.
    """
    return _build_response(None, payload.transactions, payload.client_name)


@router.post("/check-statement")
async def check_statement(file: UploadFile = File(...), client_name: str = "there"):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported right now.")

    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not set in .env")

    gemini_client = get_gemini_client(settings.GEMINI_API_KEY)

    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = tmp.name

    try:
        extraction_result = extract_transactions(tmp_path, gemini_client=gemini_client)
        categorized = categorize_transactions(extraction_result["transactions"], gemini_client=gemini_client)

        # NOTE: received_documents is empty here — in production this would
        # be looked up from wherever uploaded client documents are stored/
        # matched (a real documents table). For the demo, everything not
        # already marked received is treated as missing.
        tagged = identify_missing_documents(categorized, received_documents=set())

        missing_items = [t for t in tagged if t["needs_document"] and not t["document_received"]]
        drafts = [
            {
                "date": t["date"],
                "description": t["description"],
                "amount": t["debit"],
                "category": t["category"],
                "email_draft": build_missing_doc_email(t, client_name=client_name),
            }
            for t in missing_items
        ]

        return {
            "filename": file.filename,
            "total_transactions": len(tagged),
            "documents_needed": sum(1 for t in tagged if t["needs_document"]),
            "documents_missing": len(missing_items),
            "follow_up_drafts": drafts,
            "all_transactions": tagged,
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    finally:
        os.remove(tmp_path)

"""
Phase 1: Extraction Module (Gemini version)
--------------------------------------------
Turns a bank statement PDF into a clean list of transactions:
    {date, description, debit, credit, balance}

Strategy:
1. Try structured table extraction (pdfplumber) — works for clean,
   digitally-generated statements (most bank e-statements). Free, instant,
   no API call needed.
2. If that yields nothing usable (e.g. scanned/image PDF), fall back to
   Google Gemini's vision capability to read the statement directly and
   return structured JSON. Uses the free Gemini API tier.

NOTE ON DATA PRIVACY: Google's free tier may use submitted data to improve
their models (outside EU/UK). Fine for our own test/dummy statements —
but for Dr. Zardova's real client data, we should switch this fallback to
a paid API (Claude/OpenAI) before going live, to honor the data-privacy
commitment made to her.
"""

import json
import re
import pdfplumber
from decimal import Decimal, InvalidOperation


def clean_amount(value: str):
    """Convert '12,500.00' -> 12500.0 (float); '' -> None"""
    if not value or not value.strip():
        return None
    cleaned = value.replace(",", "").strip()
    try:
        return float(Decimal(cleaned))
    except InvalidOperation:
        return None


def extract_via_tables(pdf_path: str):
    """Attempt 1: structured table extraction. Returns list[dict] or []"""
    transactions = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                if not table or len(table) < 2:
                    continue
                header = [h.strip().lower() if h else "" for h in table[0]]

                if not any("date" in h for h in header):
                    continue

                for row in table[1:]:
                    if not row or len(row) < 5:
                        continue
                    date, narration, debit, credit, balance = row[:5]
                    if not date or not date.strip():
                        continue

                    transactions.append({
                        "date": date.strip(),
                        "description": (narration or "").strip(),
                        "debit": clean_amount(debit),
                        "credit": clean_amount(credit),
                        "balance": clean_amount(balance),
                    })
    return transactions


def extract_via_gemini_vision(pdf_path: str, gemini_client):
    """
    Attempt 2 (fallback): use Gemini to read the statement directly.
    Used when the PDF is scanned/image-based and pdfplumber can't find
    a real table structure.

    `gemini_client` should be an instantiated google.genai.Client object,
    passed in by the caller (keeps this module free of API-key handling).
    """
    from google.genai import types

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    prompt = """You are reading a bank statement. Extract every transaction row
as a JSON array. Each item must have exactly these fields:
date (as shown on the statement), description, debit (number or null),
credit (number or null), balance (number or null).

Return ONLY the JSON array — no prose, no markdown fences, nothing else."""

    response = gemini_client.models.generate_content(
        model="gemini-flash-latest",
        contents=[
            types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
            prompt,
        ],
    )

    text = response.text.strip()
    text = re.sub(r"^```json\s*|\s*```$", "", text).strip()

    return json.loads(text)


def extract_transactions(pdf_path: str, gemini_client=None):
    """
    Main entry point. Tries the cheap/fast path first (no API call),
    falls back to Gemini vision only if needed.
    """
    transactions = extract_via_tables(pdf_path)

    if transactions:
        return {"transactions": transactions, "method": "table_extraction"}

    if gemini_client is None:
        raise ValueError(
            "Table extraction found nothing — this PDF likely needs the "
            "Gemini vision fallback, but no gemini_client was provided."
        )

    transactions = extract_via_gemini_vision(pdf_path, gemini_client)
    return {"transactions": transactions, "method": "gemini_vision_fallback"}


if __name__ == "__main__":
    result = extract_transactions("sample_statement_gulf_horizon.pdf")
    print(f"Method used: {result['method']}")
    print(f"Transactions found: {len(result['transactions'])}\n")
    for tx in result["transactions"]:
        print(tx)

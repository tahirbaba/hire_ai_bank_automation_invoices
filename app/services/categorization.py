"""
Phase 2: Categorization Module
--------------------------------
Takes the clean transactions from extraction.py and assigns each one an
accounting category (from a chart of accounts), with a confidence score.

Low-confidence transactions get flagged for human review instead of being
silently auto-approved — this protects the client's books from silent
miscategorization errors.
"""

import json
import re

# Generic starter chart of accounts — replace with Dr. Zardova's real list
# once she sends it (per our email request).
DEFAULT_CHART_OF_ACCOUNTS = [
    "Client Revenue",
    "Salaries & Payroll",
    "Rent Expense",
    "Utilities",
    "Office Supplies",
    "Bank Fees & Charges",
    "Tax / VAT Payments",
    "Vendor Payments",
    "Fuel & Transportation",
    "Telecom & Internet",
    "Uncategorized / Needs Review",
]

CONFIDENCE_THRESHOLD = 0.85  # below this -> flagged for manual review


def build_prompt(transactions: list, chart_of_accounts: list) -> str:
    accounts_list = "\n".join(f"- {a}" for a in chart_of_accounts)
    tx_list = json.dumps(transactions, indent=2)

    return f"""You are an accounting assistant. Categorize each transaction below
into exactly one of these chart-of-accounts categories:

{accounts_list}

Transactions:
{tx_list}

For each transaction, return a JSON array where each item has:
- "date": same as input
- "description": same as input
- "category": one of the categories listed above (exact match)
- "confidence": a number between 0 and 1 representing how confident you are

Use "Uncategorized / Needs Review" with low confidence if a transaction is
ambiguous (e.g. could be a transfer between own accounts, unclear vendor).

Return ONLY the JSON array — no prose, no markdown fences, nothing else."""


def categorize_transactions(transactions: list, gemini_client, chart_of_accounts: list = None):
    """
    Sends transactions to Gemini for categorization. Returns each transaction
    enriched with category + confidence, plus a 'needs_review' flag for
    anything below CONFIDENCE_THRESHOLD.
    """
    if chart_of_accounts is None:
        chart_of_accounts = DEFAULT_CHART_OF_ACCOUNTS

    # Only send the fields relevant to categorization (keeps prompt small)
    slim_transactions = [
        {"date": t["date"], "description": t["description"]}
        for t in transactions
    ]

    prompt = build_prompt(slim_transactions, chart_of_accounts)

    response = gemini_client.models.generate_content(
        model="gemini-2.5-flash",
        contents=[prompt],
    )

    text = response.text.strip()
    text = re.sub(r"^```json\s*|\s*```$", "", text).strip()
    categorized = json.loads(text)

    # Merge categorization results back with the original transaction data
    # (so we don't lose debit/credit/balance fields)
    results = []
    for original, cat in zip(transactions, categorized):
        confidence = cat.get("confidence", 0)
        merged = {
            **original,
            "category": cat.get("category", "Uncategorized / Needs Review"),
            "confidence": confidence,
            "needs_review": confidence < CONFIDENCE_THRESHOLD,
        }
        results.append(merged)

    return results


if __name__ == "__main__":
    # Dry-run test with fake categorization (no API call) — just to sanity
    # check the merge logic before wiring in a real Gemini key.
    sample_transactions = [
        {"date": "07-Jun-2026", "description": "SALARY TRANSFER - STAFF PAYROLL",
         "debit": 18000.0, "credit": None, "balance": 38234.7},
        {"date": "05-Jun-2026", "description": "DEWA UTILITY BILL PAYMENT",
         "debit": 845.3, "credit": None, "balance": 56234.7},
    ]
    fake_gemini_response = [
        {"category": "Salaries & Payroll", "confidence": 0.97},
        {"category": "Utilities", "confidence": 0.94},
    ]

    merged = []
    for original, cat in zip(sample_transactions, fake_gemini_response):
        confidence = cat["confidence"]
        merged.append({
            **original,
            "category": cat["category"],
            "confidence": confidence,
            "needs_review": confidence < CONFIDENCE_THRESHOLD,
        })

    for m in merged:
        print(m)

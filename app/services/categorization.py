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


def is_real_transaction(t: dict) -> bool:
    """
    Opening/Closing balance lines have both debit AND credit as null —
    they're statement bookkeeping markers, not actual money movements.
    We must not categorize or later sync these to QuickBooks as transactions.
    """
    return t.get("debit") is not None or t.get("credit") is not None


def categorize_transactions(transactions: list, gemini_client, chart_of_accounts: list = None):
    """
    Sends transactions to Gemini for categorization. Returns each transaction
    enriched with category + confidence, plus a 'needs_review' flag for
    anything below CONFIDENCE_THRESHOLD OR anything Gemini itself couldn't
    categorize (category == "Uncategorized / Needs Review").

    Balance-marker rows (opening/closing balance — no debit or credit) are
    passed through untouched, tagged as non-transactions, and skipped from
    the categorization call entirely.
    """
    if chart_of_accounts is None:
        chart_of_accounts = DEFAULT_CHART_OF_ACCOUNTS

    real_transactions = [t for t in transactions if is_real_transaction(t)]
    marker_rows = [t for t in transactions if not is_real_transaction(t)]

    results = []

    # Balance markers: tag clearly, never send to Gemini, never flagged for
    # review (they're not something a human needs to fix — they're just
    # not transactions at all).
    for m in marker_rows:
        results.append({
            **m,
            "category": "N/A (statement balance marker)",
            "confidence": None,
            "needs_review": False,
            "is_transaction": False,
        })

    if real_transactions:
        slim_transactions = [
            {"date": t["date"], "description": t["description"]}
            for t in real_transactions
        ]
        prompt = build_prompt(slim_transactions, chart_of_accounts)

        response = gemini_client.models.generate_content(
            model="gemini-flash-latest",
            contents=[prompt],
        )

        text = response.text.strip()
        text = re.sub(r"^```json\s*|\s*```$", "", text).strip()
        categorized = json.loads(text)

        for original, cat in zip(real_transactions, categorized):
            confidence = cat.get("confidence", 0)
            category = cat.get("category", "Uncategorized / Needs Review")
            needs_review = (
                confidence < CONFIDENCE_THRESHOLD
                or "uncategorized" in category.lower()
            )
            results.append({
                **original,
                "category": category,
                "confidence": confidence,
                "needs_review": needs_review,
                "is_transaction": True,
            })

    # Preserve original chronological order (we split into two lists above)
    order = {(t["date"], t["description"]): i for i, t in enumerate(transactions)}
    results.sort(key=lambda t: order.get((t["date"], t["description"]), 0))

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

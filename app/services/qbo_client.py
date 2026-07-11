"""
Phase 3: QuickBooks Online Client
-----------------------------------
Handles:
1. Automatic access-token refresh (access tokens expire every 1 hour;
   refresh tokens last ~100 days per Intuit's docs).
2. Pushing categorized transactions into QBO as Purchase (expense) or
   Deposit (income) entries, depending on debit/credit.
3. Duplicate detection via a deterministic fingerprint, so re-running the
   same statement never creates the same transaction twice in QuickBooks.
"""

import hashlib
import requests
from datetime import datetime, timedelta


TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"


class QBOClient:
    def __init__(self, client_id, client_secret, refresh_token, realm_id, base_url, on_refresh_token_rotated=None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        self.realm_id = realm_id
        self.base_url = base_url  # sandbox or production, from settings.qbo_base_url
        # Optional callback: called with the NEW refresh token every time
        # Intuit rotates it, so callers can persist it (e.g. write to .env)
        # and survive a server restart without breaking the chain.
        self.on_refresh_token_rotated = on_refresh_token_rotated

        self.access_token = None
        self.access_token_expires_at = None

    def _refresh_access_token(self):
        """
        Exchanges the refresh_token for a new access_token. Called
        automatically whenever the current token is missing or expired —
        callers never need to think about this.
        """
        response = requests.post(
            TOKEN_URL,
            auth=(self.client_id, self.client_secret),
            headers={"Accept": "application/json"},
            data={
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
            },
        )
        if not response.ok:
            # Surface Intuit's actual error body (e.g. "invalid_grant") —
            # a bare status code alone doesn't tell us what's wrong.
            raise RuntimeError(
                f"QBO token refresh failed ({response.status_code}): {response.text}"
            )
        data = response.json()

        self.access_token = data["access_token"]
        # Intuit access tokens last 3600s (1hr) — refresh 2 min early to be safe
        self.access_token_expires_at = datetime.utcnow() + timedelta(
            seconds=data.get("expires_in", 3600) - 120
        )

        # IMPORTANT: Intuit rotates the refresh_token on every use.
        # We must save the new one, or the next refresh will fail.
        new_refresh_token = data.get("refresh_token")
        if new_refresh_token and new_refresh_token != self.refresh_token:
            self.refresh_token = new_refresh_token
            if self.on_refresh_token_rotated:
                self.on_refresh_token_rotated(new_refresh_token)

        return data

    def _get_valid_access_token(self):
        if self.access_token is None or datetime.utcnow() >= self.access_token_expires_at:
            self._refresh_access_token()
        return self.access_token

    def _headers(self):
        token = self._get_valid_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def get_company_info(self):
        url = f"{self.base_url}/v3/company/{self.realm_id}/companyinfo/{self.realm_id}"
        response = requests.get(url, headers=self._headers())
        response.raise_for_status()
        return response.json()

    def _query_accounts(self, account_type: str):
        query = f"select Id, Name, AccountType from Account where AccountType = '{account_type}'"
        url = f"{self.base_url}/v3/company/{self.realm_id}/query"
        response = requests.get(url, headers=self._headers(), params={"query": query})
        if not response.ok:
            raise RuntimeError(
                f"QBO account query failed ({response.status_code}): {response.text}"
            )
        return response.json().get("QueryResponse", {}).get("Account", [])

    def list_bank_accounts(self):
        """Bank accounts — used for the AccountRef that money moves in/out of."""
        return self._query_accounts("Bank")

    def get_income_expense_account_names(self):
        """
        Real Income + Expense account names that actually exist in this QBO
        company. Categorization should choose from THIS list (not our own
        static chart-of-accounts) so that every category maps cleanly to a
        real account — no fallback/mismatch needed.
        """
        income_accounts = self._query_accounts("Income")
        expense_accounts = self._query_accounts("Expense")
        return sorted({a["Name"] for a in income_accounts + expense_accounts})

    def _build_category_account_map(self):
        """
        Fetches real Income + Expense accounts from QBO and builds a
        category-name -> account-id map. Falls back to the first available
        Income/Expense account if no exact name match exists — this is a
        temporary safety net for the demo; before going live with real
        client data we should create proper named accounts in QBO to match
        our chart of accounts exactly (Phase 4 cleanup item).
        """
        income_accounts = self._query_accounts("Income")
        expense_accounts = self._query_accounts("Expense")

        self._income_fallback_id = income_accounts[0]["Id"] if income_accounts else None
        self._expense_fallback_id = expense_accounts[0]["Id"] if expense_accounts else None

        name_to_id = {}
        for acc in income_accounts + expense_accounts:
            name_to_id[acc["Name"].strip().lower()] = acc["Id"]

        self._category_account_map = name_to_id

    def _resolve_account_id(self, category: str, is_income: bool) -> str:
        if not hasattr(self, "_category_account_map"):
            self._build_category_account_map()

        match = self._category_account_map.get((category or "").strip().lower())
        if match:
            return match

        # No exact match — use a sane fallback rather than failing the sync.
        # These transactions should be revisited once real named accounts
        # exist in QBO (tracked via needs_review upstream in categorization).
        fallback = self._income_fallback_id if is_income else self._expense_fallback_id
        if not fallback:
            raise RuntimeError(
                f"No QBO account found for category '{category}' and no fallback "
                f"{'Income' if is_income else 'Expense'} account exists in this company."
            )
        return fallback

    @staticmethod
    def make_fingerprint(transaction: dict) -> str:
        """
        Deterministic hash of date+description+amount, used to detect
        duplicates before pushing to QBO. Same statement processed twice
        (e.g. after a crash/retry) will never create duplicate entries.
        """
        amount = transaction.get("debit") or transaction.get("credit") or 0
        raw = f"{transaction['date']}|{transaction['description']}|{amount}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def push_transaction(self, transaction: dict, seen_fingerprints: set):
        """
        Pushes a single categorized transaction into QBO as either a
        Purchase (debit/expense) or a Deposit (credit/income).
        Skips anything already seen this run, or already recorded before
        (seen_fingerprints should be loaded from persistent storage in
        production — a simple set works for the demo).
        """
        if not transaction.get("is_transaction", True):
            return {"skipped": True, "reason": "not a real transaction (balance marker)"}

        fingerprint = self.make_fingerprint(transaction)
        if fingerprint in seen_fingerprints:
            return {"skipped": True, "reason": "duplicate", "fingerprint": fingerprint}

        if transaction.get("debit"):
            payload = self._build_purchase_payload(transaction)
            endpoint = "purchase"
        else:
            payload = self._build_deposit_payload(transaction)
            endpoint = "deposit"

        url = f"{self.base_url}/v3/company/{self.realm_id}/{endpoint}"
        response = requests.post(url, headers=self._headers(), json=payload)
        if not response.ok:
            raise RuntimeError(
                f"QBO {endpoint} post failed ({response.status_code}): {response.text}"
            )

        seen_fingerprints.add(fingerprint)
        return {"skipped": False, "fingerprint": fingerprint, "qbo_response": response.json()}

    def _build_purchase_payload(self, t: dict) -> dict:
        account_id = self._resolve_account_id(t.get("category"), is_income=False)
        return {
            "PaymentType": "Cash",
            "AccountRef": {"value": "35"},  # bank account money leaves from (Checking, from our sandbox check)
            "TxnDate": t["date"],
            "Line": [{
                "Amount": t["debit"],
                "DetailType": "AccountBasedExpenseLineDetail",
                "Description": t["description"],
                "AccountBasedExpenseLineDetail": {
                    "AccountRef": {"value": account_id}
                }
            }]
        }

    def _build_deposit_payload(self, t: dict) -> dict:
        account_id = self._resolve_account_id(t.get("category"), is_income=True)
        return {
            "TxnDate": t["date"],
            "DepositToAccountRef": {"value": "35"},  # bank account money lands in (Checking)
            "Line": [{
                "Amount": t["credit"],
                "DetailType": "DepositLineDetail",
                "Description": t["description"],
                "DepositLineDetail": {
                    "AccountRef": {"value": account_id}
                }
            }]
        }

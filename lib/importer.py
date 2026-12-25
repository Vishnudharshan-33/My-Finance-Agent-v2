"""Turns parsed rows (from any file type) into v2_transactions, with dedup and auto-categorization."""
from __future__ import annotations
import datetime as dt

from lib.accounts import extract_account
from lib.categorize import guess_category, looks_like_emi, merchant_key
from lib.config import IST
from lib.db import table
from lib.parse_files import dedup_hash_for
from lib.summary import has_account_column, invalidate_caches

AUTO_AFTER_HITS = 2  # same threshold as v1: 2 confirmed answers for a merchant -> auto-categorize next time


def import_rows(rows: list[dict]) -> dict:
    """Inserts new rows (skipping dup hashes), applies learned merchant rules, returns a summary."""
    inserted = skipped = auto_categorized = accounts_filled = 0
    use_acct = has_account_column()  # False until sql/002_accounts.sql has been run
    for row in rows:
        dhash = dedup_hash_for(row)
        existing = table("v2_transactions").select("id,account" if use_acct else "id").eq("dedup_hash", dhash).execute()
        if existing.data:
            skipped += 1
            # a newer export that now knows the account: fill it in on the row we already have
            if use_acct and row.get("account") and not existing.data[0].get("account"):
                table("v2_transactions").update({"account": row["account"]}).eq("id", existing.data[0]["id"]).execute()
                accounts_filled += 1
            continue

        mkey = merchant_key(row.get("merchant"))
        category = None
        auto = False
        explicit = row.get("category")  # already confirmed by the user in an upload preview (bill photos)
        # No merchant name at all -> always goes to manual review, never auto-categorized,
        # no matter what. Auto-categorization (learned rule or keyword guess) only ever
        # applies when there's an actual merchant/shop/hospital name to go on.
        if explicit:
            category = explicit
        elif row["direction"] == "debit" and mkey:
            rule = table("v2_merchant_rules").select("category,hits").eq("merchant_key", mkey).maybe_single().execute()
            if rule and rule.data and rule.data["hits"] >= AUTO_AFTER_HITS:
                category, auto = rule.data["category"], True
            else:
                # No learned rule yet (or not confirmed enough times) - but if the merchant name
                # itself clearly says what it is (a cafe, a pharmacy, swiggy, etc.), categorize it
                # immediately instead of making the user confirm the obvious every time. Only truly
                # unrecognized merchant names still fall through to the review queue below.
                hint = guess_category(row.get("merchant"))
                if hint:
                    category, auto = hint, True
        # The one exception to "no merchant -> manual review": a debit whose own text says an EMI
        # was paid (e.g. "EMI of Rs 4,500 debited towards loan A/c") is unambiguous enough to file.
        if not category and row["direction"] == "debit" and looks_like_emi(row.get("raw_text")):
            category, auto = "EMI", True

        txn_at = row.get("txn_at") or dt.datetime.now(IST)
        payload = {
            "amount": row["amount"],
            "direction": row["direction"],
            "merchant": row.get("merchant"),
            "merchant_key": mkey,
            "category": category,
            "status": "categorized" if category else "pending",
            "source": row.get("source", "manual"),
            "auto_categorized": auto,
            "raw_text": row.get("raw_text"),
            "dedup_hash": dhash,
            "txn_at": txn_at.isoformat(),
            "note": row.get("note"),
        }
        if use_acct:
            payload["account"] = row.get("account")
        table("v2_transactions").insert(payload).execute()
        inserted += 1
        if explicit and row["direction"] == "debit" and mkey:
            _learn_rule(mkey, explicit)  # same "2 answers -> auto next time" learning as the Review page
        if auto:
            auto_categorized += 1
    invalidate_caches()
    return {"inserted": inserted, "skipped_duplicates": skipped, "auto_categorized": auto_categorized,
            "accounts_filled": accounts_filled}


def set_category(txn_id: str, category: str, *, target_category: str | None = None,
                  received_month: str | None = None) -> None:
    """Categorize a transaction and, for debits, reinforce the merchant-learning rule."""
    row = table("v2_transactions").select("merchant_key,direction").eq("id", txn_id).single().execute().data
    update = {"category": category, "status": "categorized", "auto_categorized": False}
    if target_category:
        update["target_category"] = target_category
    if received_month:
        update["received_month"] = received_month
    table("v2_transactions").update(update).eq("id", txn_id).execute()

    if row and row["direction"] == "debit" and row.get("merchant_key"):
        _learn_rule(row["merchant_key"], category)
    invalidate_caches()


def ignore_transaction(txn_id: str) -> None:
    table("v2_transactions").update({"status": "ignored"}).eq("id", txn_id).execute()
    invalidate_caches()


def reopen_transaction(txn_id: str) -> None:
    """Send an already-categorized (or ignored) transaction back to the review queue."""
    table("v2_transactions").update({"status": "pending"}).eq("id", txn_id).execute()
    invalidate_caches()


def update_transaction(txn_id: str, **fields) -> None:
    """Directly edit fields on an existing transaction (category, target_category,
    received_month, amount, merchant). Only non-None fields are applied. Clearing
    target_category/received_month is done by passing the empty string, which is
    converted to None so old reimbursement links can be removed."""
    allowed = {"category", "target_category", "received_month", "amount", "merchant", "account"}
    update = {}
    for k, v in fields.items():
        if k not in allowed or v is None:
            continue
        update[k] = v if v != "" else None
    if "account" in update and not has_account_column():
        del update["account"]  # column not created yet (sql/002_accounts.sql): ignore instead of failing
    if update:
        table("v2_transactions").update(update).eq("id", txn_id).execute()
        invalidate_caches()


def backfill_accounts() -> int:
    """Tag older transactions with an account by re-reading the SMS / statement text saved with them.
    Only rows that have no account yet are touched. Returns how many rows were tagged."""
    if not has_account_column():
        return 0
    by_label: dict[str, list[str]] = {}
    offset = 0
    while True:  # read everything first, then write: updating while paging would shift the pages
        res = (table("v2_transactions").select("id,raw_text").is_("account", "null")
               .not_.is_("raw_text", "null").order("id").range(offset, offset + 999).execute())
        for r in res.data:
            label = extract_account(r.get("raw_text"))
            if label:
                by_label.setdefault(label, []).append(r["id"])
        if len(res.data) < 1000:
            break
        offset += 1000

    tagged = 0
    for label, ids in by_label.items():  # one update per (account, 100 rows) instead of one per row
        for i in range(0, len(ids), 100):
            chunk = ids[i:i + 100]
            table("v2_transactions").update({"account": label}).in_("id", chunk).execute()
            tagged += len(chunk)
    invalidate_caches()
    return tagged


def _learn_rule(mkey: str, category: str) -> None:
    """Remember 'this merchant -> this category'. The same answer repeated AUTO_AFTER_HITS times makes
    future imports file it automatically; a different answer restarts the count."""
    existing = table("v2_merchant_rules").select("category,hits").eq("merchant_key", mkey).maybe_single().execute()
    hits = existing.data["hits"] + 1 if existing and existing.data and existing.data["category"] == category else 1
    table("v2_merchant_rules").upsert({
        "merchant_key": mkey, "category": category, "hits": hits,
        "updated_at": dt.datetime.now(IST).isoformat(),
    }).execute()

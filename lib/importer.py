"""Turns parsed rows (from any file type) into v2_transactions, with dedup and auto-categorization."""
from __future__ import annotations
import datetime as dt

from lib.categorize import guess_category, merchant_key
from lib.config import IST
from lib.db import table
from lib.parse_files import dedup_hash_for
from lib.summary import invalidate_caches

AUTO_AFTER_HITS = 2  # same threshold as v1: 2 confirmed answers for a merchant -> auto-categorize next time


def import_rows(rows: list[dict]) -> dict:
    """Inserts new rows (skipping dup hashes), applies learned merchant rules, returns a summary."""
    inserted = skipped = auto_categorized = 0
    for row in rows:
        dhash = dedup_hash_for(row)
        existing = table("v2_transactions").select("id").eq("dedup_hash", dhash).execute()
        if existing.data:
            skipped += 1
            continue

        mkey = merchant_key(row.get("merchant"))
        category = None
        auto = False
        # No merchant name at all -> always goes to manual review, never auto-categorized,
        # no matter what. Auto-categorization (learned rule or keyword guess) only ever
        # applies when there's an actual merchant/shop/hospital name to go on.
        if row["direction"] == "debit" and mkey:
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
        }
        table("v2_transactions").insert(payload).execute()
        inserted += 1
        if auto:
            auto_categorized += 1
    invalidate_caches()
    return {"inserted": inserted, "skipped_duplicates": skipped, "auto_categorized": auto_categorized}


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
        mkey = row["merchant_key"]
        existing = table("v2_merchant_rules").select("category,hits").eq("merchant_key", mkey).maybe_single().execute()
        if existing and existing.data and existing.data["category"] == category:
            hits = existing.data["hits"] + 1
        else:
            hits = 1
        table("v2_merchant_rules").upsert({
            "merchant_key": mkey, "category": category, "hits": hits,
            "updated_at": dt.datetime.now(IST).isoformat(),
        }).execute()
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
    allowed = {"category", "target_category", "received_month", "amount", "merchant"}
    update = {}
    for k, v in fields.items():
        if k not in allowed or v is None:
            continue
        update[k] = v if v != "" else None
    if update:
        table("v2_transactions").update(update).eq("id", txn_id).execute()
        invalidate_caches()

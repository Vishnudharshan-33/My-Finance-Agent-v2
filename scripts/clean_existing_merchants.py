"""One-off: re-clean merchant names for existing CSV/PDF transactions still holding raw bank
narration (UPI/..., UPI-...). Run once from the project root after pulling the parser fix:
    python3 scripts/clean_existing_merchants.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib.categorize import clean_narration_merchant, merchant_key
from lib.db import table

rows, offset = [], 0
while True:
    res = (table("v2_transactions").select("id,merchant,source")
           .in_("source", ["csv", "pdf"]).range(offset, offset + 999).execute())
    rows += res.data
    if len(res.data) < 1000:
        break
    offset += 1000

updated = 0
for r in rows:
    old = r.get("merchant")
    if not old or not old.upper().startswith("UPI"):
        continue
    new = clean_narration_merchant(old)
    if new and new != old:
        table("v2_transactions").update({"merchant": new, "merchant_key": merchant_key(new)}) \
            .eq("id", r["id"]).execute()
        updated += 1

print(f"Updated {updated} transaction(s).")

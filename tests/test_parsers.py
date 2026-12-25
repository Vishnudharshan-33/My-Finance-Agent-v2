"""Run: python3 tests/test_parsers.py  (no pytest dependency needed)"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from lib.parse_files import parse_sms_backup_xml, parse_csv_statement, dedup_hash_for
from lib.categorize import guess_category, looks_like_emi, merchant_key, normalize_category

FAILS = []


def check(name, got, want):
    status = "PASS" if got == want else "FAIL"
    if status == "FAIL":
        FAILS.append(name)
    print(f"{status}  {name}  got={got!r} want={want!r}")


# ---- SMS Backup & Restore XML ----
xml = b"""<?xml version="1.0"?>
<smses count="3">
  <sms address="SBIINB" date="1765670400000" type="1" body="Rs 450 debited at SWIGGY via UPI" />
  <sms address="HDFC" date="1765670400000" type="2" body="OTP text" />
  <sms address="ICICI" date="1765670400000" type="1" body="123456 is your OTP for Rs 450" />
</smses>"""
rows = parse_sms_backup_xml(xml)
check("xml: only 1 real transaction kept (type=2 and OTP excluded)", len(rows), 1)
check("xml: amount parsed", rows[0]["amount"] if rows else None, 450.0)
check("xml: merchant parsed", rows[0]["merchant"] if rows else None, "SWIGGY")

# ---- CSV: Debit/Credit columns ----
csv1 = b"Date,Description,Debit,Credit\n12/12/2026,SWIGGY ORDER,450.00,\n13/12/2026,SALARY CREDIT,,50000.00\n"
rows = parse_csv_statement(csv1)
check("csv debit/credit: row count", len(rows), 2)
check("csv debit/credit: first is debit", rows[0]["direction"], "debit")
check("csv debit/credit: second is credit", rows[1]["direction"], "credit")

# ---- CSV: single Amount + Type column ----
csv2 = b"Txn Date,Narration,Amount,Type\n01-Dec-2026,UBER TRIP,220.50,Dr\n02-Dec-2026,REFUND,100,Cr\n"
rows = parse_csv_statement(csv2)
check("csv amount/type: row count", len(rows), 2)
check("csv amount/type: dr mapped to debit", rows[0]["direction"], "debit")
check("csv amount/type: cr mapped to credit", rows[1]["direction"], "credit")
check("csv amount/type: amount parsed", rows[0]["amount"], 220.5)

# ---- categorize ----
check("guess_category swiggy", guess_category("SWIGGY"), "Dining")
check("guess_category zerodha", guess_category("ZERODHA BROKING"), "Investment")
check("guess_category unknown", guess_category("RANDOMSHOP123"), None)
check("merchant_key strips suffix", merchant_key("Swiggy Instamart Pvt Ltd"), "swiggy instamart")
check("merchant_key vpa", merchant_key("swiggy@ybl"), "swiggy")
check("normalize_category case-insensitive", normalize_category("dining"), "Dining")
check("normalize_category invalid", normalize_category("Nope"), None)
check("normalize_category EMI", normalize_category("emi"), "EMI")

# ---- EMI detection (word-boundary: must not trip on Premium / Gemini) ----
check("emi: explicit EMI merchant", guess_category("HDFC BANK EMI"), "EMI")
check("emi: loan merchant", guess_category("LIC Housing Loan"), "EMI")
check("emi: lender by name", guess_category("BAJAJ FINANCE LTD"), "EMI")
check("emi: 'Premium' is not EMI", guess_category("Premium Diner"), None)
check("emi: 'Gemini' is not EMI", guess_category("Gemini Studios"), None)
check("emi: sms says EMI paid", looks_like_emi("EMI of Rs 4,500 debited from A/c XX1234 towards loan"), True)
check("emi: promo 'convert to EMI' ignored", looks_like_emi("Spent Rs 12,000 at Amazon. Convert to EMI: bit.ly/x"), False)
check("emi: 'Available balance' in a real EMI sms still counts", looks_like_emi("EMI of Rs 4,500 debited. Available balance Rs 20,000"), True)
check("emi: no text", looks_like_emi(None), False)

# ---- dedup hash stable & distinguishing ----
r1 = {"amount": 100, "direction": "debit", "merchant": "A", "txn_at": "2026-12-12", "raw_text": "x"}
r2 = dict(r1, amount=200)
check("dedup hash stable for same input", dedup_hash_for(r1), dedup_hash_for(r1))
check("dedup hash differs for different amount", dedup_hash_for(r1) == dedup_hash_for(r2), False)


# ---- UPI app (GPay/PhonePe/Paytm) PDF text layout ----
from lib.parse_files import parse_upi_app_pdf_text  # noqa: E402

upi_text = (
    "01 Nov, 2026 Paid to Sri Sai Coffee \u20b935\n"
    "10:05 AM UPI Transaction ID: 132170880410\n"
    "Paid by HDFC Bank 1142\n"
    "06 Nov, 2026 Received from Thilak Kaarthik \u20b9200\n"
    "11:09 PM UPI Transaction ID: 667646445870\n"
    "Paid to HDFC Bank 1142\n"
)
rows = parse_upi_app_pdf_text(upi_text)
check("upi pdf: row count", len(rows), 2)
check("upi pdf: debit parsed", (rows[0]["amount"], rows[0]["direction"], rows[0]["merchant"]),
      (35.0, "debit", "Sri Sai Coffee"))
check("upi pdf: credit parsed", (rows[1]["amount"], rows[1]["direction"], rows[1]["merchant"]),
      (200.0, "credit", "Thilak Kaarthik"))

print("\n" + ("ALL PASS" if not FAILS else f"FAILED: {FAILS}"))
sys.exit(1 if FAILS else 0)

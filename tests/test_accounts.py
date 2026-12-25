"""Standalone tests (no pytest needed):  python3 tests/test_accounts.py
Covers account/card detection, the Rent / Credit Card Bill categories and the per-account breakdown.
Streamlit and Supabase are stubbed when missing, so this runs anywhere that has pandas."""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import streamlit  # noqa: F401
except ImportError:
    _st = types.ModuleType("streamlit")

    def _cache_data(*args, **kwargs):
        def deco(fn):
            fn.clear = lambda: None
            return fn
        return deco(args[0]) if args and callable(args[0]) else deco

    _st.cache_data = _cache_data
    _st.cache_resource = _cache_data
    sys.modules["streamlit"] = _st
try:
    import lib.db  # noqa: F401
except Exception:
    _db = types.ModuleType("lib.db")
    _db.table = lambda name: None
    sys.modules["lib.db"] = _db

import pandas as pd  # noqa: E402

from lib.accounts import (  # noqa: E402
    CASH, UNASSIGNED, account_from_statement_line, account_icon, bank_from_sender, extract_account,
)
from lib.categorize import guess_category  # noqa: E402
from lib.insights import account_breakdown, known_accounts  # noqa: E402
from lib.parse_files import parse_sms_backup_xml, parse_upi_app_pdf_text  # noqa: E402
from lib.parse_sms import parse_sms  # noqa: E402

FAILS = []


def check(name, got, want):
    ok = got == want
    if not ok:
        FAILS.append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        got={got!r}\n       want={want!r}"))


# ---------------------------------------------------------------- sender ids
check("sender HDFC", bank_from_sender("VM-HDFCBK"), "HDFC")
check("sender SBI", bank_from_sender("JD-SBIINB"), "SBI")
check("sender ICICI", bank_from_sender("AX-ICICIB"), "ICICI")
check("sender Axis", bank_from_sender("TM-AXISBK"), "Axis")
check("sender Kotak", bank_from_sender("VK-KOTAKB"), "Kotak")
check("sender unknown", bank_from_sender("AMAZON"), None)
check("sender phone number", bank_from_sender("+919876543210"), None)
check("sender None", bank_from_sender(None), None)

# ---------------------------------------------------------------- SMS -> account label
check("hdfc a/c, bank from sign-off",
      extract_account("Rs.500.00 debited from A/c XX1234 on 12-Dec-26 to VPA swiggy@ybl. -HDFC Bank"), "HDFC ••1234")
check("hdfc 'from HDFC Bank A/c *1234'",
      extract_account("Sent Rs.250.00 from HDFC Bank A/c *1234 to VPA x@ybl on 12/12/26", "VM-HDFCBK"), "HDFC ••1234")
check("icici debit card spend is a Card",
      extract_account("Rs 450.00 spent on ICICI Bank Card XX4321 on 12-Dec-26 at SWIGGY", "AX-ICICIB"), "ICICI Card ••4321")
check("hdfc credit card",
      extract_account("INR 1,500.00 spent on HDFC Bank Credit Card xx5678 at AMAZON on 12-12-2026", "VM-HDFCBK"), "HDFC Card ••5678")
check("card bill paid FROM the account, not the card",
      extract_account("Rs 500 debited from A/c XX1234 towards HDFC Credit Card XX5678 bill", "VM-HDFCBK"), "HDFC ••1234")
check("sbi style 'A/C X1234 debited by'",
      extract_account("A/C X1234 debited by 500.0 on date 12Dec26 trf to X Refno 123", "JD-SBIINB"), "SBI ••1234")
check("bank only (no number)", extract_account("Rs 100 debited via UPI to X", "VM-HDFCBK"), "HDFC")
check("nothing to go on", extract_account("Rs 100 debited at SWIGGY via UPI"), None)
check("mutual fund named SBI is NOT the paying bank",
      extract_account("Rs 5000 debited from A/c XX1234 to SBI MUTUAL FUND"), "A/c ••1234")
check("paying a bank's credit card is NOT that bank's account",
      extract_account("Rs 5000 debited from A/c XX1234 to HDFC Bank Credit Card"), "A/c ••1234")
check("debit card + account in one sms -> account",
      extract_account("Spent Rs 800 on Debit Card XX9999 at X. Avl bal A/c XX1234"), "A/c ••1234")
check("debit card only",
      extract_account("Rs 800 spent using HDFC Bank Debit Card xx9999 at X"), "HDFC Debit ••9999")
check("amount after 'A/c' is not an account number",
      extract_account("A/c debited Rs 500.00 on 12-Dec"), None)
check("long account number -> last 4", extract_account("Rs 100 debited from A/c 123456789012", "AX-AXISBK"), "Axis ••9012")
check("'ending' wording", extract_account("Credit Card ending 1234 used for Rs 99"), "Credit Card ••1234")
check("a/c no. wording", extract_account("Rs 10 debited from A/c no. XXXXXX7788 -Kotak Bank"), "Kotak ••7788")
check("empty text", extract_account(""), None)
check("None text", extract_account(None), None)

# ---------------------------------------------------------------- statement lines
check("stmt: paid by", account_from_statement_line("Paid by HDFC Bank 1142"), "HDFC ••1142")
check("stmt: paid to (money received)", account_from_statement_line("Paid to HDFC Bank 1142"), "HDFC ••1142")
check("stmt: long bank name", account_from_statement_line("Paid by State Bank Of India 7788"), "SBI ••7788")
check("stmt: unknown bank keeps its name",
      account_from_statement_line("Paid by Some Co-operative Bank 4455"), "Some Co-Operative Bank ••4455")
check("stmt: a payment line is not an account line", account_from_statement_line("Paid to Sri Sai Coffee \u20b91500"), None)
check("stmt: time/id line", account_from_statement_line("10:05 AM UPI Transaction ID: 132170880410"), None)
check("stmt: merchant w/o amount", account_from_statement_line("Paid to Sri Sai Coffee"), None)
check("stmt: None", account_from_statement_line(None), None)

# ---------------------------------------------------------------- through the real parsers
p = parse_sms("Rs 450 spent on ICICI Bank Card XX4321 at SWIGGY on 12-Dec-26", "AX-ICICIB")
check("parse_sms carries account", (p.amount, p.merchant, p.account), (450.0, "SWIGGY", "ICICI Card ••4321"))
check("parse_sms without sender still works", parse_sms("Rs 450 debited at SWIGGY via UPI").account, None)

xml = (b'<?xml version="1.0"?><smses count="1"><sms address="VM-HDFCBK" date="1765670400000" type="1" '
       b'body="Rs 450 debited from A/c XX1234 at SWIGGY via UPI" /></smses>')
rows = parse_sms_backup_xml(xml)
check("xml import: account from sender + body", rows[0]["account"] if rows else None, "HDFC ••1234")

upi = (
    "01 Nov, 2026 Paid to Sri Sai Coffee \u20b935\n10:05 AM UPI Transaction ID: 132170880410\nPaid by HDFC Bank 1142\n"
    "02 Nov, 2026 Paid to Chai Point \u20b960\n09:00 PM UPI Transaction ID: 111\n"          # no account line
    "06 Nov, 2026 Received from Thilak \u20b9200\n11:09 PM UPI Transaction ID: 667\nPaid to HDFC Bank 1142\n"
)
rows = parse_upi_app_pdf_text(upi)
check("upi pdf: account per row", [r["account"] for r in rows], ["HDFC ••1142", None, "HDFC ••1142"])

# ---------------------------------------------------------------- categories
for merchant, want in [
    ("Rent", "Rent"), ("HOUSE RENT", "Rent"), ("Rent Payment Dec", "Rent"), ("Landlord Ramesh", "Rent"),
    ("NoBroker Rent", "Rent"), ("Current Cafe", "Dining"), ("Parent Co", None), ("Rent a Car", None),
    ("Rent The Runway", None),
    ("HDFC Credit Card", "Credit Card Bill"), ("CRED", "Credit Card Bill"), ("cred.club", "Credit Card Bill"),
    ("SBI Card Payment", "Credit Card Bill"), ("ICICI CC Bill", "Credit Card Bill"), ("Amex India", "Credit Card Bill"),
    ("Credited Interest", None), ("Home Credit India", "EMI"), ("HDFC BANK EMI", "EMI"),
    ("Airtel Postpaid", "Bills"), ("BESCOM", "Bills"), ("Swiggy", "Dining"), ("Premium Diner", None),
]:
    check(f"category: {merchant!r}", guess_category(merchant), want)

# ---------------------------------------------------------------- per-account breakdown
df = pd.DataFrame({
    "amount": [500, 300, 200, 1000, 700, 250, 9000],
    "direction": ["debit"] * 7,
    "category": ["Dining", "Dining", "Travel", "Shopping", "Rent", "Dining", "Investment"],
    "account": ["HDFC ••1234", "HDFC ••1234", "HDFC Card ••5678", None, "HDFC ••1234", CASH, "HDFC ••1234"],
    "status": ["categorized"] * 7,
    "txn_month": ["2026-12"] * 7,
    "txn_at": pd.to_datetime(["2026-12-03", "2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08",
                              "2026-12-09", "2026-12-10"]).tz_localize("Asia/Kolkata"),
})
df["effective_month"] = df["txn_month"]
ab = account_breakdown(df, "2026-12")
rows_ = {r.account: (int(r.count), float(r.amount)) for r in ab.itertuples()}
check("breakdown: accounts present (Investment excluded)", set(rows_), {"HDFC ••1234", "HDFC Card ••5678", CASH, UNASSIGNED})
check("breakdown: count + amount per account", rows_["HDFC ••1234"], (3, 1500.0))
check("breakdown: untagged spend kept separate", rows_[UNASSIGNED], (1, 1000.0))
check("breakdown: biggest first, untagged last", (ab.iloc[0]["account"], ab.iloc[-1]["account"]), ("HDFC ••1234", UNASSIGNED))
check("breakdown: shares sum to 100", round(float(ab["share"].sum()), 6), 100.0)
check("breakdown: other month is empty", account_breakdown(df, "2026-11").empty, True)
check("breakdown: no account column -> empty", account_breakdown(df.drop(columns="account"), "2026-12").empty, True)
check("known_accounts", known_accounts(df), [CASH, "HDFC Card ••5678", "HDFC ••1234"])
check("known_accounts: no column", known_accounts(df.drop(columns="account")), [])
check("icons", [account_icon(x) for x in (CASH, "HDFC ••1", "HDFC Card ••2", UNASSIGNED)], ["💵", "🏦", "💳", "❔"])

print("\n" + ("ALL PASS" if not FAILS else f"FAILED ({len(FAILS)}): {FAILS}"))
sys.exit(1 if FAILS else 0)

import datetime as dt

import streamlit as st

from lib import theme
from lib.accounts import CASH
from lib.categorize import guess_category, merchant_key
from lib.config import EXPENSE_CATEGORIES, IST, INCOME_CATEGORIES, cat_emoji, month_key
from lib.db import table
from lib.insights import known_accounts
from lib.summary import has_account_column, invalidate_caches, load_all_transactions
from lib.parse_files import dedup_hash_for

theme.page_header("📝", "Manual Entry", "Log a cash spend, income or reimbursement")

kind = st.radio("Type", ["Expense (money out)", "Income / Reimbursement (money in)"], horizontal=True)

use_acct = has_account_column()  # False until sql/002_accounts.sql has been run
account_options = [CASH]
if use_acct:
    try:
        account_options = list(dict.fromkeys([CASH, *known_accounts(load_all_transactions())]))
    except Exception:  # noqa: BLE001 - the picker is a convenience, never block saving over it
        pass
pick, typed = None, ""

with theme.card("manual_form"):
    with st.form("manual_entry", clear_on_submit=True):
        c1, c2 = st.columns(2)
        amount = c1.number_input("Amount (₹)", min_value=0.01, step=1.0, format="%.2f")
        txn_date = c2.date_input("Date", value=dt.date.today())
        merchant = st.text_input("Merchant / description")

        if kind.startswith("Expense"):
            guess = guess_category(merchant) if merchant else None
            default_idx = EXPENSE_CATEGORIES.index(guess) if guess in EXPENSE_CATEGORIES else 0
            category = st.selectbox("Category", EXPENSE_CATEGORIES, index=default_idx,
                                     format_func=lambda c: f"{cat_emoji(c)} {c}")
            target_category, received_month = None, None
        else:
            category = st.selectbox("What is this income?", INCOME_CATEGORIES,
                                     format_func=lambda c: f"{cat_emoji(c)} {c}")
            target_category = None
            received_month = month_key(dt.datetime.combine(txn_date, dt.time(), tzinfo=IST))
            if category == "Reimbursement":
                target_category = st.selectbox("Which expense category does it offset?",
                                                 [c for c in EXPENSE_CATEGORIES if c != "Investment"],
                                                 format_func=lambda c: f"{cat_emoji(c)} {c}")
                received_month = st.text_input("Month the money arrived (YYYY-MM)", value=received_month)

        if use_acct:
            a1, a2 = st.columns(2)
            pick = a1.selectbox("Paid from / received in", ["— not specified —", *account_options])
            typed = a2.text_input("…or a new account", placeholder="e.g. HDFC ••1234")
        note = st.text_input("Note (optional)")
        submitted = st.form_submit_button("Save", type="primary", width="stretch")

if submitted:
    if not amount or amount <= 0:
        st.error("Enter a valid amount.")
    else:
        direction = "debit" if kind.startswith("Expense") else "credit"
        account = typed.strip() or (pick if pick and not pick.startswith("—") else None)
        txn_at = dt.datetime.combine(txn_date, dt.datetime.now().time(), tzinfo=IST)
        row = {
            "amount": amount, "direction": direction, "merchant": merchant or None,
            "merchant_key": merchant_key(merchant), "category": category,
            "target_category": target_category, "note": note or None,
            "status": "categorized", "source": "manual", "txn_at": txn_at.isoformat(),
            "received_month": received_month,
        }
        if use_acct:
            row["account"] = account
        row["dedup_hash"] = dedup_hash_for({
            "amount": amount, "direction": direction, "merchant": merchant,
            "txn_at": txn_at.isoformat(), "raw_text": f"manual-{note}-{dt.datetime.now().timestamp()}",
        })
        table("v2_transactions").insert(row).execute()
        invalidate_caches()  # so the dashboard shows it right away instead of after the cache expires
        st.success(f"Saved ₹{amount:,.2f} · {merchant or category} → {category}")
        st.toast("Logged!", icon="✨")

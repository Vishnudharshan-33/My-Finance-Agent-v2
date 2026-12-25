
import streamlit as st

from lib import theme
from lib.accounts import account_icon
from lib.categorize import guess_category
from lib.config import CAT_EMOJI, EXPENSE_CATEGORIES, INCOME_CATEGORIES, inr, month_key, now_ist, to_ist_str
from lib.db import table
from lib.summary import has_account_column
from lib.importer import ignore_transaction, reopen_transaction, set_category, update_transaction

theme.page_header("✅", "Review", "Categorize new transactions")

pending = table("v2_transactions").select("*").eq("status", "pending") \
    .order("txn_at", desc=False).limit(50).execute().data

if not pending:
    st.success("Nothing to review — everything is categorized.")
    st.stop()

st.caption(f"{len(pending)} to review.")

txn = pending[0]
is_credit = txn["direction"] == "credit"

with theme.card("review_txn"):
    when = to_ist_str(txn["txn_at"])
    if is_credit:
        st.markdown(f"### 💰 {inr(txn['amount'])} received from **{txn['merchant'] or 'Unknown'}** · {when}")
        if txn.get("account"):
            st.caption(f"{account_icon(txn['account'])} Received in **{txn['account']}**")
        st.caption("What is this for?")
        cols = st.columns(len(INCOME_CATEGORIES))
        for i, cat in enumerate(INCOME_CATEGORIES):
            if cols[i].button(f"{CAT_EMOJI.get(cat, '')} {cat}", key=f"inc_{txn['id']}_{cat}", width="stretch"):
                if cat == "Reimbursement":
                    st.session_state["awaiting_target"] = txn["id"]
                    st.rerun()
                else:
                    set_category(txn["id"], cat)
                    st.rerun()

        if st.session_state.get("awaiting_target") == txn["id"]:
            default_month = month_key(now_ist())
            month_field = st.text_input(
                "Which month did the money actually arrive? (YYYY-MM)",
                value=default_month, key=f"month_override_{txn['id']}",
                help="Doesn't have to match the month you're confirming this in — "
                     "set it to whenever the reimbursement really landed.",
            )
            st.markdown("**Which expense category does this offset?**")
            target_cols = st.columns(4)
            spend_cats = [c for c in EXPENSE_CATEGORIES if c != "Investment"]
            for i, cat in enumerate(spend_cats):
                if target_cols[i % 4].button(f"{CAT_EMOJI.get(cat, '')} {cat}",
                                              key=f"tgt_{txn['id']}_{cat}", width="stretch"):
                    received_month = month_field.strip() or default_month
                    set_category(txn["id"], "Reimbursement", target_category=cat, received_month=received_month)
                    del st.session_state["awaiting_target"]
                    st.rerun()
    else:
        hint = guess_category(txn["merchant"])
        st.markdown(f"### 💸 {inr(txn['amount'])} spent at **{txn['merchant'] or 'Unknown'}** · {when}")
        if txn.get("account"):
            st.caption(f"{account_icon(txn['account'])} Paid from **{txn['account']}**")
        if hint:
            st.caption(f"💡 Looks like **{hint}**")
        if txn.get("raw_text"):
            with st.expander("Raw text"):
                st.code(txn["raw_text"])
        cols = st.columns(4)
        for i, cat in enumerate(EXPENSE_CATEGORIES):
            if cols[i % 4].button(f"{CAT_EMOJI.get(cat, '')} {cat}", key=f"exp_{txn['id']}_{cat}",
                                   width="stretch", type="primary" if cat == hint else "secondary"):
                set_category(txn["id"], cat)
                st.rerun()

        c1, c2 = st.columns(2)
        custom = c1.text_input("Or type a custom category", key=f"custom_{txn['id']}")
        if c1.button("Save custom", key=f"savecustom_{txn['id']}") and custom.strip():
            set_category(txn["id"], custom.strip().title())
            st.rerun()
        if c2.button("🚫 Ignore this one (don't count it)", key=f"ignore_{txn['id']}"):
            ignore_transaction(txn["id"])
            st.rerun()

st.caption(f"{len(pending) - 1} more after this one.")

st.divider()
with st.expander("Edit past entries"):
    search = st.text_input("Search by merchant", key="edit_search", placeholder="Search by merchant")
    q = table("v2_transactions").select("*").neq("status", "pending") \
        .order("txn_at", desc=True).limit(200)
    if search.strip():
        q = q.ilike("merchant", f"%{search.strip()}%")
    rows = q.execute().data

    if not rows:
        st.caption("Nothing found.")
    else:
        labels = {
            r["id"]: f"{to_ist_str(r['txn_at'])} · {inr(r['amount'])} · {r['merchant'] or 'Unknown'} "
                      f"· {r['category'] or '—'} ({r['status']})"
            for r in rows
        }
        chosen_id = st.selectbox("Transaction", list(labels.keys()), format_func=lambda i: labels[i],
                                  key="edit_chosen")
        edit_txn = next(r for r in rows if r["id"] == chosen_id)
        is_credit_e = edit_txn["direction"] == "credit"
        all_cats = INCOME_CATEGORIES if is_credit_e else EXPENSE_CATEGORIES

        with st.form(key=f"edit_form_{chosen_id}"):
            new_amount = st.number_input("Amount", value=float(edit_txn["amount"]), min_value=0.0, step=1.0)
            new_merchant = st.text_input("Merchant", value=edit_txn["merchant"] or "")
            new_account = None  # stays None (= leave alone) until sql/002_accounts.sql has been run
            if has_account_column():
                new_account = st.text_input("Account", value=edit_txn.get("account") or "",
                                            placeholder="e.g. HDFC ••1234, Cash")
            cur_cat = edit_txn["category"] or all_cats[0]
            new_category = st.selectbox("Category", all_cats,
                                         index=all_cats.index(cur_cat) if cur_cat in all_cats else 0)
            new_target, new_received_month = None, None
            if is_credit_e and new_category == "Reimbursement":
                spend_cats = [c for c in EXPENSE_CATEGORIES if c != "Investment"]
                cur_target = edit_txn.get("target_category") or spend_cats[0]
                new_target = st.selectbox("Offsets which expense category?", spend_cats,
                                           index=spend_cats.index(cur_target) if cur_target in spend_cats else 0)
                new_received_month = st.text_input("Received month (YYYY-MM)",
                                                     value=edit_txn.get("received_month") or month_key(now_ist()))
            saved = st.form_submit_button("Save changes", type="primary")
            if saved:
                update_transaction(
                    chosen_id, amount=new_amount, merchant=new_merchant, category=new_category,
                    target_category=new_target, received_month=new_received_month, account=new_account,
                )
                st.success("Saved.")
                st.rerun()

        if st.button("Send back to review queue", key=f"reopen_{chosen_id}"):
            reopen_transaction(chosen_id)
            st.success("Moved back to pending.")
            st.rerun()

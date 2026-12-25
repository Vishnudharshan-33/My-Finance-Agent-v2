"""Net-spend calculation: gross spend per category minus reimbursements RECEIVED in that
window (by received_month, not by when the original expense happened - matches real cash flow,
as agreed). Investment is tracked separately and excluded from 'total spent'.

Any category you type yourself on the Review page (e.g. "Pets") counts as spending too - only
Investment is left out."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from lib.db import table

NON_SPEND_CATEGORIES = {"Investment"}


def spend_mask(df: pd.DataFrame) -> pd.Series:
    """True for categorized debits that are real spending (everything except Investment)."""
    return (df["direction"] == "debit") & df["category"].notna() & ~df["category"].isin(NON_SPEND_CATEGORIES)


@st.cache_data(ttl=45, show_spinner=False)
def load_all_transactions() -> pd.DataFrame:
    """All non-ignored transactions. Cached for 45s so moving between pages is instant;
    every write path calls invalidate_caches() so edits show up immediately."""
    rows, offset = [], 0
    while True:
        res = table("v2_transactions").select("*").neq("status", "ignored") \
            .order("txn_at", desc=True).range(offset, offset + 999).execute()
        rows += res.data
        if len(res.data) < 1000:
            break
        offset += 1000
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["txn_at"] = pd.to_datetime(df["txn_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    df["amount"] = df["amount"].astype(float)
    df["txn_month"] = df["txn_at"].dt.strftime("%Y-%m")
    # Reimbursements are credited back in whichever month the user says the money actually arrived;
    # everything else (expenses, salary, other income) counts in the month the transaction happened.
    df["effective_month"] = df["received_month"].fillna(df["txn_month"])
    return df


@st.cache_data(ttl=60, show_spinner=False)
def load_budgets() -> list[dict]:
    return table("v2_budgets").select("*").execute().data


@st.cache_data(ttl=60, show_spinner=False)
def has_account_column() -> bool:
    """False until `sql/002_accounts.sql` has been run in Supabase. Lets the app keep working (and
    explain what's missing) instead of crashing on a column that doesn't exist yet."""
    try:
        table("v2_transactions").select("account").limit(1).execute()
        return True
    except Exception:  # noqa: BLE001 - PostgREST answers 'column does not exist' with an error
        return False


def invalidate_caches() -> None:
    """Call after any write so the next page render re-reads fresh data."""
    load_all_transactions.clear()
    load_budgets.clear()
    has_account_column.clear()


def net_summary_for_month(df: pd.DataFrame, month_key: str) -> pd.DataFrame:
    """One row per spend category: gross, reimbursed, net = gross - reimbursed."""
    cols = ["category", "gross", "reimbursed", "net"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    m = df[df["effective_month"] == month_key]

    gross = m[spend_mask(m)].groupby("category").amount.sum()
    reimb = (m[(m.direction == "credit") & (m.category == "Reimbursement") & m.target_category.notna()]
             .groupby("target_category").amount.sum())

    cats = sorted(set(gross.index) | set(reimb.index))
    if not cats:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame({"category": cats})
    out["gross"] = out["category"].map(gross).fillna(0.0)
    out["reimbursed"] = out["category"].map(reimb).fillna(0.0)
    out["net"] = out["gross"] - out["reimbursed"]
    return out[(out.gross > 0) | (out.reimbursed > 0)].sort_values("net", ascending=False).reset_index(drop=True)


def investment_total(df: pd.DataFrame, month_key: str | None = None) -> float:
    if df.empty:
        return 0.0
    m = df[df.category == "Investment"]
    if month_key:
        m = m[m.effective_month == month_key]
    return float(m.amount.sum())


def income_breakdown(df: pd.DataFrame, month_key: str) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["category", "amount"])
    m = df[(df.direction == "credit") & (df.effective_month == month_key)]
    return m.groupby("category", as_index=False).amount.sum().sort_values("amount", ascending=False)


def pending_count(df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    return int((df.status == "pending").sum())


def top_transactions(df: pd.DataFrame, month_key: str, n: int = 5) -> pd.DataFrame:
    """Biggest individual debits for the month, by when the purchase actually happened."""
    cols = ["date", "merchant", "category", "amount"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    m = df[spend_mask(df) & (df.txn_month == month_key)]
    if m.empty:
        return pd.DataFrame(columns=cols)
    out = m.nlargest(n, "amount").copy()
    out["date"] = out.txn_at.dt.strftime("%d %b")
    out["merchant"] = out.merchant.fillna("Unknown")
    return out[cols]


def monthly_trend(df: pd.DataFrame, n_months: int = 6) -> pd.DataFrame:
    """Net spend per month (by effective_month) for the last n_months with any activity."""
    if df.empty:
        return pd.DataFrame(columns=["month", "net"])
    months_list = sorted(df["effective_month"].dropna().unique())[-n_months:]
    rows = [{"month": mk, "net": float(net_summary_for_month(df, mk)["net"].sum() or 0.0)} for mk in months_list]
    return pd.DataFrame(rows)


def budget_status(budgets: list[dict], df: pd.DataFrame, month_key: str) -> pd.DataFrame:
    cols = ["category", "spent", "limit", "pct"]
    if not budgets:
        return pd.DataFrame(columns=cols)
    net = net_summary_for_month(df, month_key).set_index("category")["net"]
    rows = []
    for b in budgets:
        spent = float(net.get(b["category"], 0.0))
        limit = float(b["monthly_limit"])
        rows.append({"category": b["category"], "spent": spent, "limit": limit,
                      "pct": round(spent / limit * 100) if limit else 0})
    return pd.DataFrame(rows, columns=cols)

"""Higher-level spending analytics built on top of lib.summary. Pure pandas - no Streamlit
calls and no database access - so every function here is easy to test.

Conventions (same as the rest of the app):
  * "Net" figures (gross minus reimbursements) are grouped by effective_month, i.e. the month
    the money actually moved.
  * Purchase-level views (merchants, weekdays, daily pace, biggest purchases) are grouped by
    txn_month, i.e. when you actually paid.
"""
from __future__ import annotations

import calendar
import datetime as dt

import pandas as pd

from lib.accounts import UNASSIGNED
from lib.config import EARNED_INCOME_CATEGORIES, IST, inr, month_key, shift_month
from lib.summary import investment_total, net_summary_for_month, spend_mask

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WINDOWS = {"3M": 3, "6M": 6, "12M": 12, "All": None}


# --------------------------------------------------------------------------- helpers
def active_months(df: pd.DataFrame) -> list[str]:
    """Every month that has any activity, oldest first."""
    if df.empty:
        return []
    return sorted(df["effective_month"].dropna().unique())


def window_months(df: pd.DataFrame, window: str) -> list[str]:
    months = active_months(df)
    n = WINDOWS.get(window)
    return months if n is None else months[-n:]


def _spend(df: pd.DataFrame, months: list[str] | None = None) -> pd.DataFrame:
    """Real spending rows (categorized debits, no Investment), optionally limited to purchase months."""
    if df.empty:
        return df
    sp = df[spend_mask(df)]
    if months is not None:
        sp = sp[sp["txn_month"].isin(months)]
    return sp


def pretty_name(name) -> str:
    """'SWIGGY' / 'swiggy' -> 'Swiggy'; names that already have mixed case are left alone."""
    if not isinstance(name, str) or not name.strip():
        return "Unknown"
    name = name.strip()
    return name.title() if (name.isupper() or name.islower()) else name


# --------------------------------------------------------------------------- merchants
def merchant_leaderboard(df: pd.DataFrame, months: list[str] | None = None, n: int = 8,
                         sort_by: str = "amount") -> pd.DataFrame:
    """Merchants ranked by total spend (or visit count). Names are merged on the normalised
    merchant_key, so 'SWIGGY' and 'Swiggy Instamart' land in the same bucket.
    Columns: merchant, amount, count, avg, share (percent of all spend in the window)."""
    cols = ["merchant", "amount", "count", "avg", "share"]
    sp = _spend(df, months)
    if sp.empty:
        return pd.DataFrame(columns=cols)

    merchants = sp["merchant"].tolist()
    stored_keys = sp["merchant_key"].tolist() if "merchant_key" in sp.columns else [None] * len(sp)
    keys = []
    for k, m in zip(stored_keys, merchants):
        if isinstance(k, str) and k:
            keys.append(k)
        elif isinstance(m, str) and m.strip():
            keys.append(m.strip().lower())
        else:
            keys.append("__unknown__")
    tmp = pd.DataFrame({"k": keys, "merchant": merchants, "amount": sp["amount"].astype(float).to_numpy()})

    def display(s: pd.Series) -> str:
        s = s.dropna()
        s = s[s.astype(str).str.strip() != ""]
        return pretty_name(s.mode().iat[0]) if not s.empty else "Unknown"

    g = tmp.groupby("k").agg(merchant=("merchant", display), amount=("amount", "sum"),
                              count=("amount", "size"))
    total = float(g["amount"].sum())
    g["avg"] = g["amount"] / g["count"]
    g["share"] = g["amount"] / total * 100 if total else 0.0
    g = g.sort_values([sort_by, "amount"], ascending=False).head(n).reset_index(drop=True)
    return g[cols]


# --------------------------------------------------------------------------- month by month
def monthly_leaders(df: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    """One row per month: total net spend, top category, top merchant, biggest single purchase."""
    cols = ["month", "net", "top_category", "top_category_amt", "top_merchant", "top_merchant_amt",
            "biggest_merchant", "biggest_amt", "txns"]
    rows = []
    for mk in months:
        net = net_summary_for_month(df, mk)
        total = float(net["net"].sum()) if not net.empty else 0.0
        top_cat, top_cat_amt = None, None
        if not net.empty and float(net.iloc[0]["net"]) > 0:
            top_cat, top_cat_amt = net.iloc[0]["category"], float(net.iloc[0]["net"])

        lb = merchant_leaderboard(df, [mk], n=1)
        top_m, top_m_amt = (lb.iloc[0]["merchant"], float(lb.iloc[0]["amount"])) if not lb.empty else (None, None)

        sp = _spend(df, [mk])
        big_m, big_amt = None, None
        if not sp.empty:
            big = sp.nlargest(1, "amount").iloc[0]
            big_m, big_amt = pretty_name(big["merchant"]), float(big["amount"])

        rows.append({"month": mk, "net": total, "top_category": top_cat, "top_category_amt": top_cat_amt,
                     "top_merchant": top_m, "top_merchant_amt": top_m_amt,
                     "biggest_merchant": big_m, "biggest_amt": big_amt, "txns": int(len(sp))})
    return pd.DataFrame(rows, columns=cols)


def category_matrix(df: pd.DataFrame, months: list[str]) -> pd.DataFrame:
    """Long-form month x category net spend (positive values only) - feeds the stacked bar chart."""
    frames = []
    for mk in months:
        net = net_summary_for_month(df, mk)
        if net.empty:
            continue
        part = net[net["net"] > 0][["category", "net"]].copy()
        part.insert(0, "month", mk)
        frames.append(part)
    if not frames:
        return pd.DataFrame(columns=["month", "category", "net"])
    return pd.concat(frames, ignore_index=True)


def category_mom(df: pd.DataFrame, mk: str) -> pd.DataFrame:
    """Net spend per category this month vs the previous month. 'pct' is NaN when last month was 0."""
    cols = ["category", "this", "prev", "delta", "pct"]
    cur = net_summary_for_month(df, mk).set_index("category")["net"]
    prev = net_summary_for_month(df, shift_month(mk, -1)).set_index("category")["net"]
    cats = sorted(set(cur.index) | set(prev.index))
    if not cats:
        return pd.DataFrame(columns=cols)
    out = pd.DataFrame({"category": cats})
    out["this"] = out["category"].map(cur).fillna(0.0)
    out["prev"] = out["category"].map(prev).fillna(0.0)
    out["delta"] = out["this"] - out["prev"]
    out["pct"] = (out["delta"] / out["prev"] * 100).where(out["prev"] > 0)
    out = out[(out["this"] != 0) | (out["prev"] != 0)]
    return out.reindex(out["delta"].abs().sort_values(ascending=False).index).reset_index(drop=True)[cols]


def cash_flow(df: pd.DataFrame, mk: str) -> dict:
    """Money in vs money out for one month. savings_rate is None when there's no income logged."""
    if df.empty:
        return {"income": 0.0, "spent": 0.0, "invested": 0.0, "left": 0.0, "savings_rate": None}
    m = df[df["effective_month"] == mk]
    income = float(m[(m.direction == "credit") & m.category.isin(EARNED_INCOME_CATEGORIES)].amount.sum())
    net = net_summary_for_month(df, mk)
    spent = float(net["net"].sum()) if not net.empty else 0.0
    invested = investment_total(df, mk)
    rate = (income - spent) / income * 100 if income > 0 else None
    return {"income": income, "spent": spent, "invested": invested,
            "left": income - spent - invested, "savings_rate": rate}


# --------------------------------------------------------------------------- patterns
def weekday_pattern(df: pd.DataFrame, months: list[str] | None = None) -> pd.DataFrame:
    """Total spend, visit count and share of spend by day of week (Mon..Sun, always 7 rows)."""
    out = pd.DataFrame({"weekday": WEEKDAYS, "total": 0.0, "count": 0, "share": 0.0})
    sp = _spend(df, months)
    if sp.empty:
        return out
    dow = sp["txn_at"].dt.dayofweek
    totals = sp.groupby(dow).amount.sum()
    counts = sp.groupby(dow).amount.size()
    out["total"] = [float(totals.get(i, 0.0)) for i in range(7)]
    out["count"] = [int(counts.get(i, 0)) for i in range(7)]
    grand = out["total"].sum()
    out["share"] = out["total"] / grand * 100 if grand else 0.0
    return out


def daily_cumulative(df: pd.DataFrame, mk: str, today: dt.date | None = None) -> pd.DataFrame:
    """Running total of purchases by day of month, for mk and the month before it.
    Columns: day, this, prev. For the current month 'this' stops at today (NaN afterwards)."""
    today = today or dt.datetime.now(IST).date()
    sp = _spend(df)

    def series(key: str) -> pd.Series:
        y, mo = (int(x) for x in key.split("-"))
        ndays = calendar.monthrange(y, mo)[1]
        m = sp[sp["txn_month"] == key] if not sp.empty else sp
        by_day = m.groupby(m["txn_at"].dt.day).amount.sum() if not m.empty else pd.Series(dtype=float)
        return by_day.reindex(range(1, ndays + 1), fill_value=0.0).cumsum()

    cur, prev = series(mk), series(shift_month(mk, -1))
    if mk == month_key(today):
        cur = cur.loc[: today.day]
    days = range(1, max(len(cur), len(prev)) + 1)
    out = pd.DataFrame({"day": list(days)})
    out["this"] = out["day"].map(cur)
    out["prev"] = out["day"].map(prev)
    return out


def no_spend_streak(df: pd.DataFrame, today: dt.date | None = None) -> int:
    """Consecutive days up to today with no spending at all (never counts days before your first entry)."""
    today = today or dt.datetime.now(IST).date()
    if df.empty:
        return 0
    first_day = df["txn_at"].dt.date.min()
    sp = _spend(df)
    spend_days = set(sp["txn_at"].dt.date) if not sp.empty else set()
    streak, d = 0, today
    while d >= first_day and d not in spend_days:
        streak += 1
        d -= dt.timedelta(days=1)
    return streak


def recent_transactions(df: pd.DataFrame, n: int = 8) -> pd.DataFrame:
    """Latest n transactions of any kind, newest first."""
    if df.empty:
        return df
    return df.sort_values("txn_at", ascending=False).head(n)


# --------------------------------------------------------------------------- accounts
def account_breakdown(df: pd.DataFrame, month_key: str) -> pd.DataFrame:
    """What was paid from each account/card in one month (by purchase date, gross - reimbursements
    aren't tied to an account). Columns: account, count, amount, share. Untagged spend is its own row, last."""
    cols = ["account", "count", "amount", "share"]
    if df.empty or "account" not in df.columns:
        return pd.DataFrame(columns=cols)
    sp = _spend(df, [month_key])
    if sp.empty:
        return pd.DataFrame(columns=cols)
    acct = sp["account"].fillna("").astype(str).str.strip().replace("", UNASSIGNED)
    g = (sp.assign(_a=acct).groupby("_a").agg(count=("amount", "size"), amount=("amount", "sum"))
         .reset_index().rename(columns={"_a": "account"}))
    total = float(g["amount"].sum())
    g["share"] = g["amount"] / total * 100 if total else 0.0
    g["_last"] = g["account"] == UNASSIGNED
    g = g.sort_values(["_last", "amount"], ascending=[True, False]).drop(columns="_last").reset_index(drop=True)
    return g[cols]


def known_accounts(df: pd.DataFrame) -> list[str]:
    """Every account label seen so far, alphabetical - feeds the Manual Entry picker."""
    if df.empty or "account" not in df.columns:
        return []
    s = df["account"].dropna().astype(str).str.strip()
    return sorted(a for a in s.unique() if a)


# --------------------------------------------------------------------------- plain-English highlights
def headline_insights(df: pd.DataFrame, mk: str, today: dt.date | None = None) -> list[tuple[str, str]]:
    """A few short, genuinely useful observations about month mk, as (emoji, sentence) pairs.
    Only returns the ones the data can actually support."""
    today = today or dt.datetime.now(IST).date()
    out: list[tuple[str, str]] = []
    if df.empty:
        return out

    # 1) Biggest mover vs last month (needs a meaningful base to avoid silly +900% lines).
    mom = category_mom(df, mk)
    movers = mom[(mom["prev"] >= 500) & mom["pct"].notna()]
    if not movers.empty:
        top = movers.iloc[0]
        if abs(top["pct"]) >= 15:
            arrow, word = ("📈", "up") if top["delta"] > 0 else ("📉", "down")
            out.append((arrow, f"**{top['category']}** is {word} {abs(top['pct']):.0f}% vs last month "
                               f"({inr(top['prev'])} → {inr(top['this'])})."))

    # 2) Pace vs last month at the same point in the month (only meaningful for the running month).
    if mk == month_key(today):
        pace = daily_cumulative(df, mk, today)
        row = pace[pace["day"] == today.day]
        if not row.empty and pd.notna(row.iloc[0]["this"]) and pd.notna(row.iloc[0]["prev"]) and row.iloc[0]["prev"] > 0:
            this, prev = float(row.iloc[0]["this"]), float(row.iloc[0]["prev"])
            diff = this - prev
            if abs(diff) >= 0.1 * prev:
                out.append(("🏃" if diff > 0 else "🐢",
                            f"You've spent {inr(this)} so far — {inr(abs(diff))} "
                            f"{'more' if diff > 0 else 'less'} than this point last month."))

    # 3) Most-visited merchant.
    freq = merchant_leaderboard(df, [mk], n=1, sort_by="count")
    if not freq.empty and int(freq.iloc[0]["count"]) >= 3:
        r = freq.iloc[0]
        out.append(("🔁", f"**{r['merchant']}** is your regular — {int(r['count'])} visits, "
                          f"{inr(r['amount'])} in total."))

    # 4) Busiest weekday.
    wk = weekday_pattern(df, [mk])
    if wk["total"].sum() > 0 and wk["count"].sum() >= 6:
        r = wk.loc[wk["total"].idxmax()]
        out.append(("🗓️", f"**{r['weekday']}** is your biggest spending day — {r['share']:.0f}% of this month's spend."))

    return out

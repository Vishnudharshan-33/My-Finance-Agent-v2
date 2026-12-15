"""Standalone tests for lib/summary.py + lib/insights.py (no pytest needed):
    python3 tests/test_insights.py
Streamlit and Supabase are stubbed when they aren't installed, and the database is faked,
so this runs anywhere that has pandas."""
import datetime as dt
import os
import sys
import types
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---- stubs (only used when the real packages are missing) -------------------------------------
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
except Exception:  # supabase not installed
    _db = types.ModuleType("lib.db")
    _db.table = lambda name: None
    sys.modules["lib.db"] = _db

import pandas as pd  # noqa: E402

from lib import insights, summary  # noqa: E402
from lib.categorize import merchant_key  # noqa: E402

TODAY = dt.date(2026, 12, 15)


def row(amount, direction, merchant, category, day, *, target=None, received=None, status="categorized",
        month="12"):
    return {
        "amount": amount, "direction": direction, "merchant": merchant,
        "merchant_key": merchant_key(merchant), "category": category, "target_category": target,
        "received_month": received, "status": status,
        "txn_at": f"2026-{month}-{day:02d}T10:00:00+05:30",
    }


ROWS = [
    # November
    row(500, "debit", "SWIGGY", "Dining", 3, month="11"),
    row(700, "debit", "Swiggy", "Dining", 10, month="11"),
    row(2000, "debit", "Amazon Pay", "Shopping", 12, month="11"),
    row(300, "debit", "Uber", "Travel", 20, month="11"),
    row(50000, "credit", "Employer", "Salary", 1, month="11"),
    row(5000, "debit", "Zerodha", "Investment", 5, month="11"),
    row(400, "credit", "Friend", "Reimbursement", 25, month="11", target="Dining", received="2026-12"),
    # December
    row(600, "debit", "Swiggy", "Dining", 2),
    row(450, "debit", "SWIGGY", "Dining", 9),
    row(300, "debit", "Swiggy", "Dining", 12),
    row(1500, "debit", "Amazon Pay", "Shopping", 5),
    row(200, "debit", "Uber", "Travel", 14),
    row(800, "debit", "PetShop", "Pets", 7),              # custom category must still count as spending
    row(999, "debit", "Mystery", None, 8, status="pending"),  # pending -> never counted
    row(50000, "credit", "Employer", "Salary", 1),
]


class FakeQuery:
    def __init__(self, rows):
        self.rows, self.offset = rows, 0

    def select(self, *_a, **_k):
        return self

    def neq(self, *_a, **_k):
        return self

    def order(self, *_a, **_k):
        return self

    def range(self, start, _end):
        self.offset = start
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows if self.offset == 0 else [])


summary.table = lambda name: FakeQuery(ROWS)
df = summary.load_all_transactions()


def close(a, b, tol=0.01):
    return abs(float(a) - float(b)) <= tol


def test_loader_and_net_summary():
    assert len(df) == len(ROWS)
    dec = summary.net_summary_for_month(df, "2026-12").set_index("category")
    assert list(dec.index) == ["Shopping", "Dining", "Pets", "Travel"], list(dec.index)
    assert close(dec.loc["Dining", "gross"], 1350) and close(dec.loc["Dining", "reimbursed"], 400)
    assert close(dec.loc["Dining", "net"], 950)
    assert close(dec["net"].sum(), 3450)          # includes custom 'Pets', excludes pending
    nov = summary.net_summary_for_month(df, "2026-11")
    assert close(nov["net"].sum(), 3500)          # Nov reimbursement lands in Dec, not Nov
    assert close(summary.investment_total(df, "2026-11"), 5000)
    assert summary.pending_count(df) == 1


def test_merchant_leaderboard():
    lb = insights.merchant_leaderboard(df, ["2026-12"])
    assert lb.iloc[0]["merchant"] == "Amazon Pay" and close(lb.iloc[0]["amount"], 1500)
    sw = lb[lb["merchant"] == "Swiggy"].iloc[0]
    assert sw["count"] == 3 and close(sw["amount"], 1350)         # SWIGGY / Swiggy merged
    assert close(lb["share"].sum(), 100)
    by_count = insights.merchant_leaderboard(df, ["2026-12"], sort_by="count")
    assert by_count.iloc[0]["merchant"] == "Swiggy"
    assert insights.merchant_leaderboard(df, ["2030-01"]).empty


def test_monthly_leaders():
    lead = insights.monthly_leaders(df, ["2026-11", "2026-12"]).set_index("month")
    assert lead.loc["2026-12", "top_category"] == "Shopping" and close(lead.loc["2026-12", "net"], 3450)
    assert lead.loc["2026-12", "top_merchant"] == "Amazon Pay"
    assert lead.loc["2026-12", "txns"] == 6
    assert lead.loc["2026-11", "txns"] == 4                      # Zerodha (Investment) excluded
    assert lead.loc["2026-11", "biggest_merchant"] == "Amazon Pay" and close(lead.loc["2026-11", "biggest_amt"], 2000)


def test_category_mom_and_matrix():
    mom = insights.category_mom(df, "2026-12").set_index("category")
    assert close(mom.loc["Dining", "delta"], -250) and close(mom.loc["Dining", "pct"], -20.83)
    assert close(mom.loc["Shopping", "delta"], -500)
    assert pd.isna(mom.loc["Pets", "pct"]) and close(mom.loc["Pets", "delta"], 800)
    assert mom.index[0] == "Pets"                                 # biggest absolute move first
    mat = insights.category_matrix(df, ["2026-11", "2026-12"])
    assert set(mat["month"]) == {"2026-11", "2026-12"} and (mat["net"] > 0).all()


def test_cash_flow():
    dec = insights.cash_flow(df, "2026-12")
    assert close(dec["income"], 50000) and close(dec["spent"], 3450) and close(dec["savings_rate"], 93.1)
    nov = insights.cash_flow(df, "2026-11")
    assert close(nov["invested"], 5000) and close(nov["left"], 50000 - 3500 - 5000)
    assert insights.cash_flow(pd.DataFrame(), "2026-12")["savings_rate"] is None


def test_weekday_pattern():
    wk = insights.weekday_pattern(df, ["2026-12"])
    assert list(wk["weekday"]) == insights.WEEKDAYS
    assert close(wk["total"].sum(), 3850) and wk["count"].sum() == 6   # gross purchases, not netted
    assert close(wk["share"].sum(), 100)


def test_daily_cumulative_and_streak():
    pace = insights.daily_cumulative(df, "2026-12", TODAY)
    assert len(pace) == 30                                         # November has 30 days
    assert close(pace.loc[pace.day == 15, "this"].iloc[0], 3850)
    assert pace.loc[pace.day == 16, "this"].isna().iloc[0]          # nothing plotted past today
    assert close(pace.loc[pace.day == 15, "prev"].iloc[0], 3200)
    assert insights.no_spend_streak(df, TODAY) == 1                 # Dec 14 had a spend, Dec 15 none
    assert insights.no_spend_streak(df, dt.date(2026, 12, 14)) == 0
    assert insights.no_spend_streak(pd.DataFrame(), TODAY) == 0


def test_headlines_and_windows():
    lines = insights.headline_insights(df, "2026-12", TODAY)
    assert lines and all(isinstance(e, str) and isinstance(t, str) for e, t in lines)
    assert any("Shopping" in t for _, t in lines)                   # biggest mover vs November
    assert any("Swiggy" in t for _, t in lines)                     # most visited merchant
    assert insights.window_months(df, "3M") == ["2026-11", "2026-12"]
    assert insights.window_months(df, "All") == ["2026-11", "2026-12"]
    assert insights.headline_insights(pd.DataFrame(), "2026-12", TODAY) == []


def test_shift_month():
    from lib.config import shift_month
    assert shift_month("2026-01", -1) == "2025-12"
    assert shift_month("2026-12", 1) == "2027-01"
    assert shift_month("2026-03", -14) == "2025-01"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)

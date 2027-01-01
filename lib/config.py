"""Shared config, constants and small helpers for Expense Tracker v2."""
from __future__ import annotations
import datetime as dt
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

EXPENSE_CATEGORIES = [
    "Dining", "Groceries", "Travel", "Shopping",
    "Bills", "Rent", "Home", "Credit Card Bill", "EMI", "Entertainment", "Health", "Investment", "Other",
]
# Investment is tracked but excluded from "total spent" (it's money set aside, not spent).
SPEND_CATEGORIES = [c for c in EXPENSE_CATEGORIES if c != "Investment"]

INCOME_CATEGORIES = ["Reimbursement", "Salary", "Other Income"]
# Income that is real new money (reimbursements only offset an expense, so they're not "income").
EARNED_INCOME_CATEGORIES = [c for c in INCOME_CATEGORIES if c != "Reimbursement"]

CAT_EMOJI = {
    "Dining": "🍽️", "Groceries": "🛒", "Travel": "🚕", "Shopping": "🛍️",
    "Bills": "💡", "Rent": "🏠", "Home": "🛠️", "Credit Card Bill": "💳", "EMI": "🏦", "Entertainment": "🎬", "Health": "💊", "Investment": "📈",
    "Other": "📦", "Reimbursement": "↩️", "Salary": "💼", "Other Income": "💰",
}

# One colour per category, reused by every chart so a category always looks the same.
CAT_COLORS = {
    "Dining": "#f59e0b", "Groceries": "#34d399", "Travel": "#60a5fa", "Shopping": "#f472b6",
    "Bills": "#a78bfa", "Rent": "#84cc16", "Home": "#c084fc", "Credit Card Bill": "#818cf8", "EMI": "#f97316", "Entertainment": "#fb7185", "Health": "#2dd4bf", "Investment": "#facc15",
    "Other": "#94a3b8", "Reimbursement": "#38bdf8", "Salary": "#4ade80", "Other Income": "#a3e635",
}
_FALLBACK_COLORS = ["#22d3ee", "#fb923c", "#a3e635", "#e879f9", "#38bdf8", "#f87171"]


def cat_emoji(cat: str | None) -> str:
    """Emoji for a category; custom categories typed in the Review page get a tag icon."""
    return CAT_EMOJI.get(cat or "", "🏷️")


def cat_color(cat: str | None) -> str:
    if cat in CAT_COLORS:
        return CAT_COLORS[cat]
    # Stable colour for custom categories (same name -> same colour on every rerun).
    return _FALLBACK_COLORS[sum(ord(ch) for ch in (cat or "")) % len(_FALLBACK_COLORS)]


def cat_colors(cats) -> dict[str, str]:
    return {c: cat_color(c) for c in cats}


def inr(n: float) -> str:
    n = float(n) if n is not None else 0.0
    if n != n:  # NaN never equals itself - cheaper than importing math just for this
        n = 0.0
    return f"₹{n:,.0f}" if n == int(n) else f"₹{n:,.2f}"


def inr_short(n: float) -> str:
    """Compact rupee format for tight spaces: ₹950, ₹12.4k, ₹1.2L (lakh), ₹3.4Cr (crore)."""
    n = float(n) if n is not None else 0.0
    if n != n:  # NaN
        n = 0.0
    sign = "-" if n < 0 else ""
    a = abs(n)
    if a >= 1e7:
        return f"{sign}₹{a / 1e7:.1f}Cr"
    if a >= 1e5:
        return f"{sign}₹{a / 1e5:.1f}L"
    if a >= 1e4:
        return f"{sign}₹{a / 1e3:.1f}k"
    return f"{sign}₹{a:,.0f}"


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def to_ist_str(iso_str: str, fmt: str = "%Y-%m-%d") -> str:
    """Supabase returns timestamptz columns as UTC ISO strings (it stores txn_at normalized to
    UTC regardless of the tz it was inserted with), so slicing the raw string directly shows the
    wrong date whenever the local time is before 5:30am IST (midnight-only dates from PDF/CSV
    statements hit this every time). Always convert to IST before formatting for display."""
    s = iso_str.replace("Z", "+00:00")
    d = dt.datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(IST).strftime(fmt)


def month_key(d: dt.datetime | dt.date) -> str:
    return d.strftime("%Y-%m")


def shift_month(key: str, delta: int) -> str:
    """'2026-01', -1 -> '2025-12'. Works across year boundaries in either direction."""
    y, m = (int(x) for x in key.split("-"))
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12}-{idx % 12 + 1:02d}"


def month_bounds(year: int, month: int) -> tuple[dt.datetime, dt.datetime]:
    start = dt.datetime(year, month, 1, tzinfo=IST)
    end = dt.datetime(year + (month // 12), (month % 12) + 1, 1, tzinfo=IST)
    return start, end


def month_label(key: str) -> str:
    return dt.datetime.strptime(key, "%Y-%m").strftime("%B %Y")


def month_short(key: str) -> str:
    return dt.datetime.strptime(key, "%Y-%m").strftime("%b '%y")

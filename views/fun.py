import datetime as dt

import streamlit as st

from lib import theme
from lib.config import EXPENSE_CATEGORIES, month_key, now_ist
from lib.insights import active_months, cash_flow, merchant_leaderboard
from lib.summary import budget_status, load_all_transactions, load_budgets, pending_count, spend_mask

theme.page_header("🎮", "Fun Zone", "Level up by tracking consistently — badges, streaks and milestones")

df = load_all_transactions()
if df.empty:
    theme.empty_state("🌱", "Nothing to play with yet", "Track a few transactions and come back — your level and badges start here.")
    st.stop()

# ---------------------------------------------------------------- the numbers behind every badge
today = now_ist().date()
mk = month_key(now_ist())
sp = df[spend_mask(df)]
hours = sp["txn_at"].dt.hour


def no_spend_days() -> tuple[int, int]:
    """(longest run, total) of days with zero spending since your first entry. Records, so they never drop."""
    spend_days = set(sp["txn_at"].dt.date)
    day, best, run, total = df["txn_at"].dt.date.min(), 0, 0, 0
    while day <= today:
        if day in spend_days:
            run = 0
        else:
            run += 1
            total += 1
            best = max(best, run)
        day += dt.timedelta(days=1)
    return best, total


def count_cat(cat: str) -> int:
    return int((sp["category"] == cat).sum())


n_txn = len(df)
streak, zero_days = no_spend_days()
months = active_months(df)
months_active = len(months)
pending = pending_count(df)
budgets = load_budgets()
bs = budget_status(budgets, df, mk) if budgets else None
budgets_on_track = bool(budgets) and not bs.empty and bool((bs["pct"] < 100).all())
savings = max(cash_flow(df, mk)["savings_rate"] or 0, 0)

on_track_months = 0
saver_months = 0
for m in months:
    if budgets:
        b = budget_status(budgets, df, m)
        if not b.empty and (b["spent"] > 0).any() and (b["pct"] < 100).all():
            on_track_months += 1
    if (cash_flow(df, m)["savings_rate"] or 0) >= 20:
        saver_months += 1

top_merchant = merchant_leaderboard(df, n=1, sort_by="count")
inv = df[(df["category"] == "Investment") & (df["direction"] == "debit")]
n_merchants = len(merchant_leaderboard(df, n=999))
n_categories = int(sp["category"].nunique())
n_custom = len(set(sp["category"].dropna().unique()) - set(EXPENSE_CATEGORIES))
n_categorized = int((df["status"] == "categorized").sum())
pct_categorized = n_categorized / n_txn * 100 if n_txn >= 100 else 0
n_invest = len(inv)
n_salary = int((df["category"] == "Salary").sum())
n_reimb = int((df["category"] == "Reimbursement").sum())
n_small = int((sp["amount"] < 100).sum())
n_big = int((sp["amount"] >= 2000).sum())
n_night = int((hours < 5).sum())
n_early = int(((hours >= 5) & (hours < 8)).sum())
n_weekend = int((sp["txn_at"].dt.dayofweek >= 5).sum())
n_notes = int(df["note"].fillna("").astype(str).str.strip().ne("").sum()) if "note" in df.columns else 0
n_manual = int((df["source"] == "manual").sum()) if "source" in df.columns else 0
n_sources = int(df["source"].nunique()) if "source" in df.columns else 0
days_logged = int(df["txn_at"].dt.date.nunique())
loyal = int(top_merchant.iloc[0]["count"]) if not top_merchant.empty else 0
total_spent = float(sp["amount"].sum())
total_invested = float(inv["amount"].sum())

# (icon, name, description, current, target, unit, tier)
GROUPS = {
    ("🔥", "Habits", "show up, keep showing up"): [
        ("📥", "First Steps", "Log your first transaction", n_txn, 1, "", "bronze"),
        ("🌱", "Warming Up", "Track 100 transactions", n_txn, 100, "", "bronze"),
        ("💯", "Ledger Legend", "Track 300 transactions", n_txn, 300, "", "silver"),
        ("🏔️", "Data Hoarder", "Track 1,000 transactions", n_txn, 1000, "", "gold"),
        ("🧘", "Streak Keeper", "Best no-spend streak: 5 days", streak, 5, " days", "bronze"),
        ("⚔️", "Week Warrior", "Best no-spend streak: 10 days", streak, 10, " days", "silver"),
        ("🛡️", "Unstoppable", "Best no-spend streak: 21 days", streak, 21, " days", "gold"),
        ("📅", "Getting Serious", "Be active across 4 months", months_active, 4, " mo", "bronze"),
        ("🗓️", "Old Timer", "Be active across 8 months", months_active, 8, " mo", "silver"),
        ("🎂", "Year-Rounder", "Be active across 12 months", months_active, 12, " mo", "gold"),
        ("📝", "Regular Logger", "Log something on 30 different days", days_logged, 30, " days", "bronze"),
        ("🚗", "Daily Driver", "Log something on 100 different days", days_logged, 100, " days", "silver"),
        ("🧊", "Frugal Month", "30 no-spend days in total", zero_days, 30, " days", "silver"),
        ("🏴‍☠️", "Frugal Master", "90 no-spend days in total", zero_days, 90, " days", "gold"),
    ],
    ("🎯", "Money skills", "the grown-up stuff"): [
        ("📋", "Budget Planner", "Set budgets for 6 categories", len(budgets), 6, "", "bronze"),
        ("🎯", "Budget Boss", "Every budget under 100% this month", int(budgets_on_track), 1, "", "silver"),
        ("📆", "Disciplined", "3 months with every budget on track", on_track_months, 3, " mo", "silver"),
        ("🔒", "Iron Will", "6 months with every budget on track", on_track_months, 6, " mo", "gold"),
        ("🏦", "Big Saver", "Save 30%+ of income this month", savings, 30, "%", "silver"),
        ("💎", "Super Saver", "Save 50%+ of income this month", savings, 50, "%", "gold"),
        ("🐷", "Saver Streak", "3 months saving 20%+ of income", saver_months, 3, " mo", "silver"),
        ("📭", "Inbox Zero", "Nothing left to review (50+ transactions)", int(pending == 0 and n_txn >= 50), 1, "", "bronze"),
        ("🗂️", "Organised", "Categorize 150 transactions", n_categorized, 150, "", "silver"),
        ("🧼", "Perfectionist", "95%+ of transactions categorized (100+ tracked)", pct_categorized, 95, "%", "gold"),
        ("📈", "Investor", "Log 3 investments", n_invest, 3, "", "bronze"),
        ("🚀", "SIP Star", "Log 12 investments", n_invest, 12, "", "gold"),
        ("🏗️", "Wealth Builder", "Invest ₹50,000 in total", total_invested, 50000, "₹", "gold"),
        ("💼", "Steady Income", "Log 3 salary credits", n_salary, 3, "", "silver"),
        ("🤝", "Settled Up", "Log 5 reimbursements", n_reimb, 5, "", "silver"),
        ("🧾", "Lakh Tracked", "Track ₹1,00,000 of spending", total_spent, 100000, "₹", "silver"),
        ("🏛️", "Five Lakh Club", "Track ₹5,00,000 of spending", total_spent, 500000, "₹", "gold"),
    ],
    ("🍕", "Lifestyle", "what your spending says about you"): [
        ("🍜", "Foodie", "40 dining transactions", count_cat("Dining"), 40, "", "bronze"),
        ("🛒", "Grocery Guru", "25 grocery runs", count_cat("Groceries"), 25, "", "bronze"),
        ("🧳", "Jetsetter", "25 travel transactions", count_cat("Travel"), 25, "", "silver"),
        ("🍿", "Binge Watcher", "12 entertainment transactions", count_cat("Entertainment"), 12, "", "bronze"),
        ("💪", "Wellness Warrior", "8 health transactions", count_cat("Health"), 8, "", "bronze"),
        ("🛍️", "Retail Therapy", "30 shopping transactions", count_cat("Shopping"), 30, "", "silver"),
        ("🔌", "Adulting", "15 bill payments", count_cat("Bills"), 15, "", "bronze"),
        ("🌈", "Rainbow", "Spend across 8 categories", n_categories, 8, "", "silver"),
        ("🏷️", "Trendsetter", "Create your own category", n_custom, 1, "", "bronze"),
    ],
    ("🎲", "Quirky", "small things worth a medal"): [
        ("🏪", "Merchant Hopper", "20 distinct merchants", n_merchants, 20, "", "bronze"),
        ("🧭", "Explorer", "50 distinct merchants", n_merchants, 50, "", "silver"),
        ("❤️", "Loyal Customer", "Visit one merchant 20 times", loyal, 20, "", "silver"),
        ("🪙", "Penny Pincher", "60 purchases under ₹100", n_small, 60, "", "silver"),
        ("🦉", "Night Owl", "15 purchases between midnight and 5 AM", n_night, 15, "", "bronze"),
        ("🐦", "Early Bird", "20 purchases between 5 and 8 AM", n_early, 20, "", "bronze"),
        ("🎉", "Weekend Warrior", "40 weekend purchases", n_weekend, 40, "", "bronze"),
        ("💸", "Big Ticket", "5 purchases of ₹2,000 or more", n_big, 5, "", "silver"),
        ("✍️", "Hands-on", "25 manual entries", n_manual, 25, "", "bronze"),
        ("📖", "Storyteller", "Add a note to 20 transactions", n_notes, 20, "", "silver"),
        ("🧩", "Multi-source", "Import from all 4 sources", n_sources, 4, "", "gold"),
    ],
}
BADGES = [b for rows in GROUPS.values() for b in rows]


def is_on(b) -> bool:
    return b[3] >= b[4]


def progress(b) -> float:
    return min(b[3] / b[4], 1.0) if b[4] else 0.0


def fmt(x, unit: str) -> str:
    if unit == "₹":
        return f"₹{x:,.0f}"
    return f"{x:.0f}{unit}" if float(x).is_integer() or x >= 10 else f"{x:.1f}{unit}"


def card_html(b) -> str:
    icon, name, desc, cur, target, unit, tier = b
    on = is_on(b)
    tail = ""
    if on:
        tail = '<div class="b-done">✓ Unlocked</div>'
    elif target > 1:
        tail = (f'<div class="b-p">{theme.esc(fmt(cur, unit))} / {theme.esc(fmt(target, unit))}</div>'
                f'<div class="bar"><span style="width:{max(progress(b) * 100, 2):.0f}%"></span></div>')
    return (f'<div class="badge-card {"on" if on else "off"} t-{tier}">'
            f'<div class="b-top"><span class="b-ico">{icon}</span><span class="b-tier">{tier}</span></div>'
            f'<div class="b-t">{theme.esc(name)}</div><div class="b-d">{theme.esc(desc)}</div>{tail}</div>')


def grid(badges) -> None:
    theme.md_html(f'<div class="badge-grid">{"".join(card_html(b) for b in badges)}</div>')


earned = sum(is_on(b) for b in BADGES)

# ---------------------------------------------------------------- level & XP
TIER_XP = {"bronze": 10, "silver": 20, "gold": 40}
badge_xp = sum(TIER_XP[b[6]] for b in BADGES if is_on(b))
xp = n_txn * 2 + streak * 8 + months_active * 15 + (20 if pending == 0 else 0) + (30 if budgets_on_track else 0) + badge_xp
PER_LEVEL = 200
level = xp // PER_LEVEL + 1
into_level = xp % PER_LEVEL
TITLES = ["Rookie Tracker", "Budget Apprentice", "Ledger Regular", "Money Mindful", "Savings Strategist",
          "Finance Pro", "Cashflow Master", "Wealth Architect", "Legend of the Ledger"]
title = TITLES[min(level - 1, len(TITLES) - 1)]

theme.section("Your level", "earned from tracking habits, not how much you spend")
with theme.card("level"):
    c1, c2 = st.columns([1, 2.2], vertical_alignment="center")
    with c1:
        theme.md_html(f'<div class="stat-big">Lv {level}</div><div class="stat-cap">{theme.esc(title)}</div>')
    with c2:
        theme.md_html(f'''<div class="bar" style="height:14px">
            <span style="width:{into_level / PER_LEVEL * 100:.0f}%"></span></div>
            <div class="sb-cap" style="margin-top:.4rem">{into_level} / {PER_LEVEL} XP to Lv {level + 1}
            · {xp} XP total · {badge_xp} from badges</div>''')

# ---------------------------------------------------------------- next up
locked = sorted((b for b in BADGES if not is_on(b)), key=lambda b: -progress(b))
theme.section("Next up", "the badges you're closest to")
if locked:
    grid(locked[:4])
else:
    theme.empty_state("🏆", "Every badge unlocked", "You've cleared the whole board. Legend.")

# ---------------------------------------------------------------- all badges
theme.section("All badges", f"{earned}/{len(BADGES)} unlocked · bronze +10 XP, silver +20, gold +40")
tabs = st.tabs([f"{icon} {label} · {sum(is_on(b) for b in rows)}/{len(rows)}"
                for (icon, label, _), rows in GROUPS.items()])
for tab, ((_, _, tagline), rows) in zip(tabs, GROUPS.items()):
    with tab:
        theme.md_html(f'<div class="stat-cap" style="margin:.2rem 0 .8rem">{theme.esc(tagline)}</div>')
        grid(rows)

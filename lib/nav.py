"""Single source of truth for the app's pages. app.py builds the router from this, the sidebar
renders from it, and the Home page's quick-action cards read from it - add a page here once."""
from __future__ import annotations

import streamlit as st

# key, file, title, icon, sidebar section, one-line description
PAGES = [
    {"key": "home", "path": "views/home.py", "title": "Home", "icon": "🏠", "section": "Overview",
     "desc": "Your money at a glance", "default": True},
    {"key": "dashboard", "path": "views/dashboard.py", "title": "Dashboard", "icon": "📊", "section": "Overview",
     "desc": "Monthly breakdown, top merchants & budgets"},
    {"key": "yearly", "path": "views/yearly.py", "title": "Yearly", "icon": "📅", "section": "Overview",
     "desc": "Year in review — 12 months, categories & year-over-year"},
    {"key": "insights", "path": "views/insights.py", "title": "Insights", "icon": "🔎", "section": "Overview",
     "desc": "Monthly leaders, merchants & spending patterns"},
    {"key": "upload", "path": "views/upload.py", "title": "Upload", "icon": "📤", "section": "Money",
     "desc": "Import SMS exports or bank statements"},
    {"key": "review", "path": "views/review.py", "title": "Review", "icon": "✅", "section": "Money",
     "desc": "Categorize new transactions"},
    {"key": "manual", "path": "views/manual_entry.py", "title": "Manual Entry", "icon": "📝", "section": "Money",
     "desc": "Log a cash spend, income or reimbursement"},
    {"key": "budgets", "path": "views/budgets.py", "title": "Budgets", "icon": "🎯", "section": "Money",
     "desc": "Set monthly limits per category"},
    {"key": "chat", "path": "views/chat.py", "title": "Chat", "icon": "💬", "section": "Extras",
     "desc": "Ask about your spending in plain English"},
    {"key": "fun", "path": "views/fun.py", "title": "Fun Zone", "icon": "🎮", "section": "Extras",
     "desc": "Levels, badges & streaks"},
]


def build() -> tuple[list[dict], dict[str, list]]:
    """Returns (items, sections). Each item is a PAGES entry plus its st.Page under 'page'.
    'sections' is the {section: [st.Page, ...]} mapping that st.navigation expects."""
    items: list[dict] = []
    sections: dict[str, list] = {}
    for p in PAGES:
        page = st.Page(p["path"], title=p["title"], icon=p["icon"], default=p.get("default", False))
        items.append({**p, "page": page})
        sections.setdefault(p["section"], []).append(page)
    return items, sections

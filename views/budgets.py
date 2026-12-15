import streamlit as st

from lib import theme
from lib.config import SPEND_CATEGORIES, cat_emoji, inr
from lib.db import table

theme.page_header("🎯", "Budgets", "Set a monthly limit per category — 0 means no limit")

existing = {b["category"]: b["monthly_limit"] for b in table("v2_budgets").select("*").execute().data}

with theme.card("budget_form"):
    with st.form("budget_form"):
        cols = st.columns(2)
        values = {}
        for i, cat in enumerate(SPEND_CATEGORIES):
            with cols[i % 2]:
                values[cat] = st.number_input(f"{cat_emoji(cat)} {cat}", min_value=0.0, step=100.0,
                                               value=float(existing.get(cat, 0)), key=f"budget_{cat}")
        saved = st.form_submit_button("Save budgets", type="primary", width="stretch")

if saved:
    for cat, limit in values.items():
        if limit > 0:
            table("v2_budgets").upsert({"category": cat, "monthly_limit": limit}).execute()
        elif cat in existing:
            table("v2_budgets").delete().eq("category", cat).execute()
    st.success("Budgets saved.")
    st.balloons()
    st.rerun()

if existing:
    theme.section("Current budgets")
    with theme.card("budget_table"):
        st.dataframe(
            [{"Category": f"{cat_emoji(cat)} {cat}", "Monthly limit": inr(limit)} for cat, limit in existing.items()],
            width="stretch", hide_index=True,
        )

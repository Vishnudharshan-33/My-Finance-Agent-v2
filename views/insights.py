import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib import theme
from lib.config import cat_color, cat_colors, cat_emoji, inr, inr_short, month_key, month_label, month_short, now_ist
from lib.insights import (
    WEEKDAYS, WINDOWS, active_months, cash_flow, category_matrix, category_mom, daily_cumulative,
    headline_insights, merchant_leaderboard, monthly_leaders, weekday_pattern, window_months,
)
from lib.summary import load_all_transactions

theme.page_header("🔎", "Insights", "The useful cuts: who got your money, which month peaked, and when you spend")

df = load_all_transactions()
if df.empty:
    theme.empty_state("📭", "No transactions yet", "Insights appear once you've imported or added some.")
    st.stop()

months_all = active_months(df)
cur = month_key(now_ist())
c1, c2, _ = st.columns([1, 1.2, 1.6], vertical_alignment="bottom")
with c1:
    st.caption("Month focus")
    sel = st.selectbox("Month", sorted(months_all, reverse=True), format_func=month_label,
                       index=0 if cur not in months_all else sorted(months_all, reverse=True).index(cur),
                       label_visibility="collapsed")
with c2:
    st.caption("Time window")
    win = st.segmented_control("Window", list(WINDOWS), default="6M", label_visibility="collapsed") or "6M"
wmonths = window_months(df, win)

insight_lines = headline_insights(df, sel)
if insight_lines:
    theme.section("Highlights", month_label(sel))
    theme.insight_cards(insight_lines[:4])

tab_months, tab_merch, tab_patterns, tab_flow = st.tabs(
    ["📅 Monthly leaders", "🏪 Merchants", "🧭 Patterns", "💰 Cash flow"])

# ------------------------------------------------------------------ monthly leaders
with tab_months:
    leaders = monthly_leaders(df, wmonths)
    theme.section("Top spend, month by month", f"last {len(wmonths)} active month(s)")
    if leaders.empty:
        theme.empty_state("📭", "Nothing in this window")
    else:
        mat = category_matrix(df, wmonths)
        if not mat.empty:
            with theme.card("stack"):
                mat = mat.assign(label=mat["month"].map(month_short))
                order = [month_short(m) for m in wmonths]
                fig = px.bar(mat, x="label", y="net", color="category", barmode="stack",
                             category_orders={"label": order}, color_discrete_map=cat_colors(mat["category"].unique()))
                fig.update_traces(hovertemplate="%{fullData.name}<br>₹%{y:,.0f}<extra></extra>")
                fig.update_yaxes(tickprefix="₹", tickformat="~s")
                theme.show_fig(fig, height=340, key="ins_stack")

        rows = leaders.sort_values("month", ascending=False)
        table = rows.assign(
            Month=rows["month"].map(month_label),
            Net=rows["net"].map(inr),
            TopCategory=[f"{cat_emoji(c)} {c} · {inr(a)}" if c and pd.notna(a) else "—"
                         for c, a in zip(rows["top_category"], rows["top_category_amt"])],
            TopMerchant=[f"{m} · {inr(a)}" if m and pd.notna(a) else "—" for m, a in zip(rows["top_merchant"], rows["top_merchant_amt"])],
            Biggest=[f"{m} · {inr(a)}" if m and pd.notna(a) else "—" for m, a in zip(rows["biggest_merchant"], rows["biggest_amt"])],
            Txns=rows["txns"],
        )[["Month", "Net", "TopCategory", "TopMerchant", "Biggest", "Txns"]]
        table.columns = ["Month", "Net spent", "Top category", "Top merchant", "Biggest purchase", "Txns"]
        st.dataframe(table, width="stretch", hide_index=True)

    theme.section("Category movers", f"{month_label(sel)} vs previous month")
    mom = category_mom(df, sel)
    if mom.empty:
        st.caption("Not enough data to compare.")
    else:
        view = mom.head(8)
        fig = go.Figure(go.Bar(
            x=view["delta"], y=[f"{cat_emoji(c)} {c}" for c in view["category"]], orientation="h",
            marker_color=["#fb7185" if d > 0 else "#34d399" for d in view["delta"]],
            customdata=view[["this", "prev"]].to_numpy(),
            hovertemplate="%{y}<br>Change ₹%{x:,.0f}<br>Now ₹%{customdata[0]:,.0f} · before ₹%{customdata[1]:,.0f}<extra></extra>",
        ))
        fig.update_yaxes(autorange="reversed")
        fig.update_xaxes(tickprefix="₹", tickformat="~s", zeroline=True, zerolinecolor="#2a3a5e")
        with theme.card("movers"):
            theme.show_fig(fig, height=max(200, 44 * len(view) + 40), key="ins_movers")
        st.caption("Red = spent more than last month, green = spent less.")

# ------------------------------------------------------------------ merchants
with tab_merch:
    theme.section("Merchant leaderboard", f"{win} window · similar names are merged")
    by_amt = merchant_leaderboard(df, wmonths, n=8)
    by_cnt = merchant_leaderboard(df, wmonths, n=8, sort_by="count")
    if by_amt.empty:
        theme.empty_state("🏪", "No merchant spend in this window")
    else:
        left, right = st.columns(2, gap="large")
        with left:
            with theme.card("m_amt"):
                st.markdown("**💸 Where the money went**")
                top = float(by_amt["amount"].max())
                theme.rank_list([{
                    "name": r["merchant"], "value": inr(r["amount"]), "pct": r["amount"] / top * 100,
                    "meta": f"{r['share']:.0f}% of spend · {int(r['count'])} visits",
                    "color": "linear-gradient(90deg,#34d399,#60a5fa)",
                } for _, r in by_amt.iterrows()])
        with right:
            with theme.card("m_cnt"):
                st.markdown("**🔁 Most visited**")
                top = float(by_cnt["count"].max())
                theme.rank_list([{
                    "name": r["merchant"], "value": f"{int(r['count'])}×", "pct": r["count"] / top * 100,
                    "meta": f"avg {inr(r['avg'])} per visit · {inr(r['amount'])} total",
                    "color": "linear-gradient(90deg,#a78bfa,#f472b6)",
                } for _, r in by_cnt.iterrows()])

# ------------------------------------------------------------------ patterns
with tab_patterns:
    left, right = st.columns(2, gap="large")
    with left:
        theme.section("Day of week", f"{win} window")
        wk = weekday_pattern(df, wmonths)
        if wk["total"].sum() <= 0:
            st.caption("No spend in this window.")
        else:
            peak = wk["total"].idxmax()
            fig = go.Figure(go.Bar(
                x=wk["weekday"], y=wk["total"],
                marker_color=["#34d399" if i == peak else "#2a3f66" for i in range(7)],
                customdata=wk[["share", "count"]].to_numpy(),
                hovertemplate="%{x}<br>₹%{y:,.0f} · %{customdata[0]:.0f}% of spend<br>%{customdata[1]} purchases<extra></extra>",
            ))
            fig.update_yaxes(tickprefix="₹", tickformat="~s")
            with theme.card("weekday"):
                theme.show_fig(fig, height=300, key="ins_weekday")
            r = wk.loc[peak]
            st.caption(f"Peak day: **{WEEKDAYS[peak]}** — {r['share']:.0f}% of spending ({inr(r['total'])}).")
    with right:
        theme.section("Pace", f"{month_label(sel)} vs the month before")
        pace = daily_cumulative(df, sel)
        if pace[["this", "prev"]].isna().all().all() or (pace["this"].fillna(0).max() == 0 and pace["prev"].fillna(0).max() == 0):
            st.caption("No purchases to chart.")
        else:
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=pace["day"], y=pace["prev"], name="Previous month", mode="lines",
                                     line=dict(color="#64748b", width=2, dash="dot"),
                                     hovertemplate="Day %{x}<br>₹%{y:,.0f}<extra>previous</extra>"))
            fig.add_trace(go.Scatter(x=pace["day"], y=pace["this"], name=month_short(sel), mode="lines",
                                     line=dict(color="#34d399", width=3), fill="tozeroy",
                                     fillcolor="rgba(52,211,153,.12)",
                                     hovertemplate="Day %{x}<br>₹%{y:,.0f}<extra>this month</extra>"))
            fig.update_yaxes(tickprefix="₹", tickformat="~s")
            fig.update_xaxes(title="Day of month")
            with theme.card("pace"):
                theme.show_fig(fig, height=300, key="ins_pace")
            st.caption("Running total of purchases — are you ahead of or behind last month's pace?")

# ------------------------------------------------------------------ cash flow
with tab_flow:
    theme.section("Money in vs out", month_label(sel))
    cf = cash_flow(df, sel)
    if cf["income"] <= 0 and cf["spent"] <= 0 and cf["invested"] <= 0:
        theme.empty_state("💰", "No income or spending logged for this month")
    else:
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Income", inr(cf["income"]), help="Salary + other income (reimbursements only offset spending).")
        m2.metric("Net spent", inr(cf["spent"]))
        m3.metric("Invested", inr(cf["invested"]))
        m4.metric("Left over", inr(cf["left"]), delta_color="normal",
                  delta=f"{cf['savings_rate']:.0f}% saved" if cf["savings_rate"] is not None else None)
        if cf["income"] > 0:
            parts = [("Spent", cf["spent"], "#fb7185"), ("Invested", cf["invested"], "#facc15"),
                     ("Left over", max(cf["left"], 0), "#34d399")]
            fig = go.Figure()
            for name, val, color in parts:
                fig.add_trace(go.Bar(y=["Income"], x=[val], name=name, orientation="h", marker_color=color,
                                     hovertemplate=f"{name}<br>₹%{{x:,.0f}}<extra></extra>"))
            fig.update_layout(barmode="stack", showlegend=True)
            fig.update_yaxes(visible=False)
            fig.update_xaxes(tickprefix="₹", tickformat="~s")
            with theme.card("flow"):
                theme.show_fig(fig, height=170, key="ins_flow")
            if cf["left"] < 0:
                st.caption(f"⚠️ You spent and invested {inr_short(-cf['left'])} more than you earned this month.")

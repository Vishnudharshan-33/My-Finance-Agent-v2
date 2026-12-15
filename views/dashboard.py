import plotly.express as px
import streamlit as st

from lib import theme
from lib.config import cat_color, cat_colors, cat_emoji, inr, month_key, month_label, now_ist, shift_month
from lib.insights import merchant_leaderboard
from lib.summary import (
    budget_status, income_breakdown, investment_total, load_all_transactions, load_budgets,
    monthly_trend, net_summary_for_month, pending_count, top_transactions,
)

theme.page_header("📊", "Dashboard", "One month, fully broken down")

df = load_all_transactions()
if df.empty:
    theme.empty_state("📭", "No transactions yet", "Upload a statement or add one manually first.")
    st.stop()

months = sorted(df["effective_month"].dropna().unique(), reverse=True)
cur = month_key(now_ist())
top_l, top_r = st.columns([1, 2], vertical_alignment="center")
sel_month = top_l.selectbox("Month", months, format_func=month_label,
                            index=months.index(cur) if cur in months else 0, label_visibility="collapsed")
pending = pending_count(df)
if pending:
    top_r.page_link("views/review.py", label=f"{pending} transaction(s) waiting for review", icon="⚠️")

net = net_summary_for_month(df, sel_month)
prev_net = net_summary_for_month(df, shift_month(sel_month, -1))
invest = investment_total(df, sel_month)
income = income_breakdown(df, sel_month)

total_net = float(net["net"].sum()) if not net.empty else 0.0
total_gross = float(net["gross"].sum()) if not net.empty else 0.0
total_reimb = float(net["reimbursed"].sum()) if not net.empty else 0.0
prev_total = float(prev_net["net"].sum()) if not prev_net.empty else 0.0
delta = f"{(total_net - prev_total) / prev_total * 100:+.0f}% vs last month" if prev_total > 0 else None

c1, c2, c3, c4 = st.columns(4)
c1.metric("Net spent", inr(total_net), delta, delta_color="inverse",
          help="Gross spend minus reimbursements received this month, regardless of which "
               "month the original expense happened in.")
c2.metric("Gross spent", inr(total_gross))
c3.metric("Reimbursed", inr(total_reimb))
c4.metric("Invested", inr(invest), help="Money set aside — excluded from spend totals and charts.")

# ---- category breakdown
theme.section("Where it went", "net of reimbursements")
if net.empty:
    theme.empty_state("🍃", "No spend recorded for this month")
else:
    pos = net[net["net"] > 0]
    left, right = st.columns(2, gap="large")
    with left:
        with theme.card("donut"):
            if pos.empty:
                theme.empty_state("🍃", "Everything was reimbursed")
            else:
                fig = px.pie(pos, names="category", values="net", hole=0.64, color="category",
                             color_discrete_map=cat_colors(pos["category"]))
                fig.update_traces(textposition="outside", textinfo="percent", sort=False,
                                  marker=dict(line=dict(color="#0a0f1e", width=3)),
                                  hovertemplate="%{label}<br>₹%{value:,.0f} · %{percent}<extra></extra>")
                fig.add_annotation(text=f"<b>{inr(total_net)}</b><br><span style='font-size:11px'>net spent</span>",
                                   showarrow=False, font=dict(size=20, color="#f4f8ff"))
                fig.update_layout(showlegend=True, legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center"))
                theme.show_fig(fig, height=330, key="dash_donut")
    with right:
        with theme.card("grossreimb"):
            melt = net.melt(id_vars="category", value_vars=["gross", "reimbursed"], var_name="type",
                            value_name="amount")
            fig = px.bar(melt, x="category", y="amount", color="type", barmode="group",
                         color_discrete_map={"gross": "#60a5fa", "reimbursed": "#34d399"})
            fig.update_traces(hovertemplate="%{x}<br>₹%{y:,.0f}<extra></extra>")
            fig.update_yaxes(tickprefix="₹", tickformat="~s")
            theme.show_fig(fig, height=330, key="dash_gross")

    with st.expander("Category table"):
        show = net.copy()
        for c in ["gross", "reimbursed", "net"]:
            show[c] = show[c].map(inr)
        show.insert(0, "", net["category"].map(cat_emoji))
        st.dataframe(show, width="stretch", hide_index=True)
        st.download_button("Download CSV", net.to_csv(index=False), f"net_spend_{sel_month}.csv", "text/csv")

# ---- merchants + biggest transactions
theme.section("A closer look")
merchants = merchant_leaderboard(df, [sel_month], n=6)
txns = top_transactions(df, sel_month, 6)
left, right = st.columns(2, gap="large")
with left:
    with theme.card("merchants"):
        st.markdown("**🏆 Top merchants**")
        if merchants.empty:
            st.caption("No spend yet this month.")
        else:
            top_amt = float(merchants["amount"].max())
            theme.rank_list([{
                "name": r["merchant"], "value": inr(r["amount"]), "pct": r["amount"] / top_amt * 100,
                "meta": f"{int(r['count'])} visit{'s' if r['count'] != 1 else ''} · avg {inr(r['avg'])}",
                "color": "linear-gradient(90deg,#34d399,#60a5fa)",
            } for _, r in merchants.iterrows()])
with right:
    with theme.card("biggest"):
        st.markdown("**💥 Biggest transactions**")
        if txns.empty:
            st.caption("No spend yet this month.")
        else:
            top_amt = float(txns["amount"].max())
            theme.rank_list([{
                "name": r["merchant"], "value": inr(r["amount"]), "pct": r["amount"] / top_amt * 100,
                "meta": f"{r['date']} · {cat_emoji(r['category'])} {r['category']}",
                "color": cat_color(r["category"]),
            } for _, r in txns.iterrows()])

trend = monthly_trend(df)
if len(trend) > 1:
    theme.section("Trend", "net spend, last 6 active months")
    with theme.card("trend"):
        fig = px.area(trend, x="month", y="net")
        fig.update_traces(line=dict(color="#34d399", width=3), fillcolor="rgba(52,211,153,.15)",
                          mode="lines+markers", marker=dict(size=8, color="#34d399"),
                          hovertemplate="%{x}<br>₹%{y:,.0f}<extra></extra>")
        fig.update_yaxes(tickprefix="₹", tickformat="~s")
        theme.show_fig(fig, height=260, key="dash_trend")

# ---- budgets + income
budgets = load_budgets()
left, right = st.columns(2, gap="large")
with left:
    theme.section("Budgets", month_label(sel_month))
    with theme.card("budgets"):
        if budgets:
            theme.budget_bars(budget_status(budgets, df, sel_month))
        else:
            st.caption("No budgets set yet — add some on the Budgets page.")
with right:
    theme.section("Income received", month_label(sel_month))
    with theme.card("income"):
        if income.empty:
            st.caption("No income logged this month.")
        else:
            top_amt = float(income["amount"].max())
            theme.rank_list([{
                "name": r["category"], "value": inr(r["amount"]), "pct": r["amount"] / top_amt * 100,
                "color": cat_color(r["category"]),
            } for _, r in income.iterrows()])

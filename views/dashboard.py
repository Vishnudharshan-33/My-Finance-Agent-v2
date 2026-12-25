import plotly.express as px
import streamlit as st

from lib import theme
from lib.config import cat_color, cat_colors, cat_emoji, inr, month_key, month_label, now_ist, shift_month
from lib.accounts import account_icon
from lib.insights import account_breakdown, merchant_leaderboard
from lib.summary import (
    budget_status, income_breakdown, investment_total, load_all_transactions, load_budgets,
    has_account_column, monthly_trend, net_summary_for_month, pending_count, spend_mask, top_transactions,
)

theme.page_header("📊", "Dashboard", "One month, fully broken down")

df = load_all_transactions()
if df.empty:
    theme.empty_state("📭", "No transactions yet", "Upload a statement or add one manually first.")
    st.stop()

months = sorted(df["effective_month"].dropna().unique(), reverse=True)
cur = month_key(now_ist())
top_l, top_m, top_r = st.columns([1.1, 1.7, 1.1], vertical_alignment="center")
export_slot = top_r.container()  # filled at the bottom, once every number on the page has been computed
sel_month = top_l.selectbox("Month", months, format_func=month_label,
                            index=months.index(cur) if cur in months else 0, label_visibility="collapsed")
pending = pending_count(df)
if pending:
    top_m.page_link("views/review.py", label=f"{pending} transaction(s) waiting for review", icon="⚠️")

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

# ---- which account / card paid
theme.section("Paid from", "gross purchases this month, by account or card")
with theme.card("accounts"):
    if not has_account_column():
        st.info("Account tracking needs one small database update. Run **sql/002_accounts.sql** in the "
                "Supabase SQL editor, then reload this page.")
    else:
        flash = st.session_state.pop("_acct_flash", None)
        if flash:
            st.success(flash)
        acc = account_breakdown(df, sel_month)
        if "account" not in df.columns:
            st.caption("The account column was just created - give it a few seconds, then refresh the page.")
        elif acc.empty:
            st.caption("No spend yet this month.")
        else:
            top_amt = float(acc["amount"].max())
            theme.rank_list([{
                "name": f"{account_icon(r['account'])} {r['account']}",
                "value": inr(r["amount"]), "pct": r["amount"] / top_amt * 100,
                "meta": f"{int(r['count'])} transaction{'s' if r['count'] != 1 else ''} · {r['share']:.0f}% of spend",
                "color": "linear-gradient(90deg,#a78bfa,#60a5fa)",
            } for _, r in acc.iterrows()])

        untagged = 0
        if "account" in df.columns:
            blank = df["account"].isna() | (df["account"].astype(str).str.strip() == "")
            untagged = int((spend_mask(df) & blank).sum())
        if untagged:
            with st.expander(f"{untagged} older transaction{'s' if untagged != 1 else ''} without an account"):
                st.caption("Reads the account / card from the original message saved with each transaction. "
                           "Manual entries and some statements have no message - set those under "
                           "Review → Edit past entries.")
                if st.button("Detect accounts from saved messages", key="acct_backfill"):
                    from lib.importer import backfill_accounts  # lazy: only needed on click
                    with st.spinner("Reading saved messages..."):
                        n = backfill_accounts()
                    st.session_state["_acct_flash"] = (
                        f"Tagged {n} transaction{'s' if n != 1 else ''}." if n
                        else "Nothing more could be detected from the saved messages.")
                    st.rerun()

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


# ---- whole-dashboard image export (built last so it reuses every number computed above)
@st.cache_data(show_spinner=False, ttl=600)
def _report_png(month, net, prev_total, invest, merchants, txns, trend, budget_df, income):
    from lib import report  # imported lazily so the dashboard still loads if matplotlib is missing
    return report.build_dashboard_png(month=month, net=net, prev_total=prev_total, invest=invest,
                                      merchants=merchants, txns=txns, trend=trend, budgets=budget_df,
                                      income=income)


with export_slot:
    try:
        png = _report_png(sel_month, net, prev_total, invest, merchants, txns, trend,
                          budget_status(budgets, df, sel_month) if budgets else None, income)
        st.download_button("Export image", png, f"dashboard_{sel_month}.png", "image/png",
                           icon=":material/image:", width="stretch", key="dash_export",
                           help="Download this month's dashboard as one PNG")
    except ImportError:
        st.caption("Image export needs matplotlib: `pip install matplotlib`")
    except Exception as e:  # noqa: BLE001 - never let the export break the dashboard itself
        st.caption(f"Couldn't build the image: {e}")

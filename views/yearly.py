import calendar

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib import theme
from lib.config import cat_color, cat_colors, cat_emoji, inr, inr_short, now_ist
from lib.insights import cash_flow, category_matrix, merchant_leaderboard, pretty_name
from lib.summary import load_all_transactions, net_summary_for_month, pending_count, spend_mask

MONTHS = [calendar.month_abbr[i] for i in range(1, 13)]

theme.page_header("📅", "Yearly", "Twelve months, one picture")

df = load_all_transactions()
if df.empty:
    theme.empty_state("📭", "No transactions yet", "Upload a statement or add one manually first.")
    st.stop()


def month_keys(year: str) -> list[str]:
    return [f"{year}-{i:02d}" for i in range(1, 13)]


def year_table(frame: pd.DataFrame, year: str) -> pd.DataFrame:
    rows = []
    for i, mk in enumerate(month_keys(year)):
        net = net_summary_for_month(frame, mk)
        cf = cash_flow(frame, mk)
        rows.append({
            "mk": mk, "Month": MONTHS[i],
            "net": float(net["net"].sum()) if not net.empty else 0.0,
            "gross": float(net["gross"].sum()) if not net.empty else 0.0,
            "reimbursed": float(net["reimbursed"].sum()) if not net.empty else 0.0,
            "income": float(cf["income"]), "invested": float(cf["invested"]),
        })
    return pd.DataFrame(rows)


def with_month_label(mat: pd.DataFrame) -> pd.DataFrame:
    out = mat.copy()
    out["Month"] = out["month"].map(lambda m: MONTHS[int(m[5:]) - 1])
    return out


years = sorted({m[:4] for m in df["effective_month"].dropna().unique()}, reverse=True)
now = now_ist()
cur_year = str(now.year)

top_l, top_m, _ = st.columns([1, 2.2, 1.2], vertical_alignment="center")
sel = top_l.selectbox("Year", years, index=years.index(cur_year) if cur_year in years else 0,
                      label_visibility="collapsed")
pending = pending_count(df)
if pending:
    top_m.page_link("views/review.py", label=f"{pending} transaction(s) waiting for review", icon="⚠️")

# a part-way-through year is compared with the same stretch of last year, not with all of it
partial = sel == cur_year
months_n = now.month if partial else 12
prev_year = str(int(sel) - 1)
has_prev = prev_year in years

yt = year_table(df, sel)
mks = month_keys(sel)
tot_net = float(yt["net"].sum())
tot_gross = float(yt["gross"].sum())
tot_reimb = float(yt["reimbursed"].sum())
tot_income = float(yt["income"].sum())
tot_invested = float(yt["invested"].sum())
spend_months = int((yt["net"] > 0).sum())
avg = tot_net / spend_months if spend_months else 0.0
rate = (tot_income - tot_net) / tot_income * 100 if tot_income > 0 else None

delta = None
if has_prev:
    prev_total = float(year_table(df, prev_year).head(months_n)["net"].sum())
    if prev_total > 0:
        same = f"vs same months of {prev_year}" if partial else f"vs {prev_year}"
        delta = f"{(tot_net - prev_total) / prev_total * 100:+.0f}% {same}"

c1, c2, c3, c4 = st.columns(4)
c1.metric(f"Net spent · {sel}", inr(tot_net), delta, delta_color="inverse",
          help="Gross spend minus reimbursements received, summed over the year.")
c2.metric("Average / month", inr(round(avg)), f"over {spend_months} active month{'s' if spend_months != 1 else ''}",
          delta_color="off")
c3.metric("Income earned", inr(tot_income),
          f"{rate:.0f}% kept" if rate is not None else None, delta_color="off",
          help="Salary and other income. Reimbursements are not counted as income.")
c4.metric("Invested", inr(tot_invested), help="Money set aside — excluded from spend totals.")

# ---- category totals for the year (used by several sections below)
mat = category_matrix(df, mks)
cat_tot = (mat.groupby("category", as_index=False)["net"].sum().sort_values("net", ascending=False)
           if not mat.empty else pd.DataFrame(columns=["category", "net"]))

# ---- highlights
lines: list[tuple[str, str]] = []
active = yt[yt["net"] > 0]
if len(active) >= 2:
    hi = active.loc[active["net"].idxmax()]
    lo = active.loc[active["net"].idxmin()]
    lines.append(("📈", f"**{hi['Month']}** was your heaviest month — {inr(hi['net'])}."))
    lines.append(("🌿", f"**{lo['Month']}** was your lightest — {inr(lo['net'])}."))
if not cat_tot.empty and cat_tot["net"].sum() > 0:
    t = cat_tot.iloc[0]
    lines.append(("🏷️", f"**{t['category']}** led the year — {inr(t['net'])} "
                        f"({t['net'] / cat_tot['net'].sum() * 100:.0f}% of spend)."))
if rate is not None:
    if rate >= 0:
        lines.append(("💰", f"You kept **{rate:.0f}%** of what you earned."))
    else:
        lines.append(("⚠️", f"Spending outran income by **{inr(abs(tot_income - tot_net))}** this year."))
if lines:
    theme.section("Year highlights", f"{sel} at a glance")
    theme.insight_cards(lines[:4])

if tot_net == 0 and tot_income == 0 and tot_invested == 0:
    theme.empty_state("🍃", f"Nothing recorded in {sel}")
    st.stop()

# ---- month by month
theme.section("Month by month", "net spend" + (" vs income" if tot_income > 0 else ""))
with theme.card("yr_months"):
    peak = yt["net"].max()
    colors = ["#fbbf24" if (v == peak and v > 0) else "#34d399" for v in yt["net"]]
    fig = go.Figure()
    fig.add_bar(x=yt["Month"], y=yt["net"], name="Net spent", marker_color=colors,
                hovertemplate="%{x}<br>₹%{y:,.0f}<extra>Net spent</extra>")
    if tot_income > 0:
        fig.add_scatter(x=yt["Month"], y=yt["income"], name="Income", mode="lines+markers",
                        line=dict(color="#60a5fa", width=3), marker=dict(size=7),
                        hovertemplate="%{x}<br>₹%{y:,.0f}<extra>Income</extra>")
    if spend_months:
        fig.add_hline(y=avg, line_dash="dot", line_color="#fbbf24", line_width=1.5,
                      annotation_text=f"avg {inr_short(avg)}", annotation_font_color="#fbbf24",
                      annotation_position="top left")
    fig.update_yaxes(tickprefix="₹", tickformat="~s")
    theme.show_fig(fig, height=340, key="yr_months")

# ---- where the year went
if not cat_tot.empty:
    theme.section("Where the year went", "net of reimbursements")
    left, right = st.columns(2, gap="large")
    with left:
        with theme.card("yr_donut"):
            fig = px.pie(cat_tot, names="category", values="net", hole=0.64, color="category",
                         color_discrete_map=cat_colors(cat_tot["category"]))
            fig.update_traces(textposition="outside", textinfo="percent", sort=False,
                              marker=dict(line=dict(color="#0a0f1e", width=3)),
                              hovertemplate="%{label}<br>₹%{value:,.0f} · %{percent}<extra></extra>")
            fig.add_annotation(text=f"<b>{inr(cat_tot['net'].sum())}</b><br><span style='font-size:11px'>{sel}</span>",
                               showarrow=False, font=dict(size=20, color="#f4f8ff"))
            fig.update_layout(showlegend=True, legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center"))
            theme.show_fig(fig, height=340, key="yr_donut")
    with right:
        with theme.card("yr_stack"):
            long = with_month_label(mat)
            fig = px.bar(long, x="Month", y="net", color="category",
                         color_discrete_map=cat_colors(long["category"].unique()),
                         category_orders={"Month": MONTHS})
            fig.update_traces(hovertemplate="%{x} · %{fullData.name}<br>₹%{y:,.0f}<extra></extra>")
            fig.update_yaxes(tickprefix="₹", tickformat="~s")
            fig.update_layout(showlegend=False)
            theme.show_fig(fig, height=340, key="yr_stack")

    # ---- heatmap: category x month
    theme.section("Heatmap", "brighter = heavier spend")
    with theme.card("yr_heat"):
        pivot = (with_month_label(mat).pivot_table(index="category", columns="Month", values="net", aggfunc="sum")
                 .reindex(columns=MONTHS).fillna(0.0))
        pivot = pivot.loc[pivot.sum(axis=1).sort_values(ascending=False).index]
        fig = px.imshow(pivot.values, x=MONTHS, y=[f"{cat_emoji(c)} {c}" for c in pivot.index], aspect="auto",
                        color_continuous_scale=[[0, "#0d1629"], [1, "#34d399"]])
        fig.update_traces(hovertemplate="%{y} · %{x}<br>₹%{z:,.0f}<extra></extra>", xgap=3, ygap=3)
        fig.update_layout(coloraxis_showscale=False)
        theme.show_fig(fig, height=max(200, 46 * len(pivot) + 60), key="yr_heat")

# ---- merchants + biggest transactions
theme.section("A closer look", f"all of {sel}")
merchants = merchant_leaderboard(df, mks, n=8)
sp = df[spend_mask(df) & df["txn_month"].astype(str).str.startswith(sel)]
big = sp.nlargest(6, "amount") if not sp.empty else sp
left, right = st.columns(2, gap="large")
with left:
    with theme.card("yr_merch"):
        st.markdown("**🏆 Top merchants**")
        if merchants.empty:
            st.caption("No spend recorded this year.")
        else:
            top_amt = float(merchants["amount"].max())
            theme.rank_list([{
                "name": r["merchant"], "value": inr(r["amount"]), "pct": r["amount"] / top_amt * 100,
                "meta": f"{int(r['count'])} visit{'s' if r['count'] != 1 else ''} · avg {inr(r['avg'])}",
                "color": "linear-gradient(90deg,#34d399,#60a5fa)",
            } for _, r in merchants.iterrows()])
with right:
    with theme.card("yr_big"):
        st.markdown("**💥 Biggest transactions**")
        if big.empty:
            st.caption("No spend recorded this year.")
        else:
            top_amt = float(big["amount"].max())
            theme.rank_list([{
                "name": pretty_name(r["merchant"]), "value": inr(r["amount"]), "pct": r["amount"] / top_amt * 100,
                "meta": f"{r['txn_at'].strftime('%d %b')} · {cat_emoji(r['category'])} {r['category']}",
                "color": cat_color(r["category"]),
            } for _, r in big.iterrows()])

# ---- year over year, by category
if has_prev and not cat_tot.empty:
    pmat = category_matrix(df, month_keys(prev_year)[:months_n])
    if not pmat.empty:
        ptot = pmat.groupby("category")["net"].sum()
        yoy = pd.DataFrame({"category": cat_tot["category"].tolist()})
        yoy[sel] = cat_tot["net"].tolist()
        yoy[prev_year] = yoy["category"].map(ptot).fillna(0.0)
        theme.section("Year over year", f"{sel} vs {prev_year}" + (" · same months" if partial else ""))
        with theme.card("yr_yoy"):
            melt = yoy.melt(id_vars="category", value_vars=[prev_year, sel], var_name="Year", value_name="amount")
            fig = px.bar(melt, x="category", y="amount", color="Year", barmode="group",
                         color_discrete_map={sel: "#34d399", prev_year: "#60a5fa"})
            fig.update_traces(hovertemplate="%{x}<br>₹%{y:,.0f}<extra>%{fullData.name}</extra>")
            fig.update_yaxes(tickprefix="₹", tickformat="~s")
            theme.show_fig(fig, height=320, key="yr_yoy")

# ---- numbers table + export
with st.expander("Month-by-month table"):
    show = yt[["Month", "gross", "reimbursed", "net", "income", "invested"]].copy()
    raw = show.copy()
    for c in ["gross", "reimbursed", "net", "income", "invested"]:
        show[c] = show[c].map(inr)
    show.columns = ["Month", "Gross", "Reimbursed", "Net spent", "Income", "Invested"]
    st.dataframe(show, width="stretch", hide_index=True)
    st.download_button("Download CSV", raw.to_csv(index=False), f"year_{sel}.csv", "text/csv")

import streamlit as st

from lib import nav, theme
from lib.config import inr, month_key, month_label, now_ist, shift_month
from lib.insights import headline_insights, no_spend_streak, recent_transactions
from lib.summary import (
    budget_status, load_all_transactions, load_budgets, monthly_trend, net_summary_for_month, pending_count,
)

now = now_ist()
mk = month_key(now)
df = load_all_transactions()
pending = pending_count(df)
_, nudge = theme.season()

# mood chip, from how much of this month's total budget is used so far (None = no budgets set)
_pct_used = None
if not df.empty:
    _budgets_home = load_budgets()
    if _budgets_home:
        _bs_home = budget_status(_budgets_home, df, mk)
        _lim_home = float(_bs_home["limit"].sum())
        if _lim_home > 0:
            _pct_used = float(_bs_home["spent"].sum()) / _lim_home * 100
mood_emoji, mood_label = theme.money_mood(_pct_used)

name = theme.esc(theme.USER_NAME)
chips = []
if df.empty:
    chips.append(theme.chip("Start by uploading a statement", "info"))
else:
    chips.append(theme.chip(f"{pending} to review", "warn") if pending else theme.chip("All caught up", "ok"))
    streak = no_spend_streak(df)
    if streak >= 1:
        chips.append(theme.chip(f"🔥 {streak}-day no-spend streak", "info"))
    chips.append(theme.chip(f"{len(df)} transactions tracked"))
    chips.append(theme.chip(f"{mood_emoji} {mood_label}", "info"))
    if streak in (3, 7, 14, 30, 60, 90) and st.session_state.get("_streak_cel") != streak:
        st.session_state["_streak_cel"] = streak
        st.toast(f"{streak}-day no-spend streak!", icon="🔥")

theme.hero(
    f"{theme.greeting()}, <b>{name}</b>",
    nudge,
    chips,
    eyebrow=now.strftime("%A · %d %B %Y"),
)

if df.empty:
    theme.empty_state("🌱", "Nothing tracked yet",
                      "Upload an SMS export or bank statement, or add a cash spend manually.")
    c1, c2 = st.columns(2)
    c1.page_link("views/upload.py", label="Upload a file", icon="📤", width="stretch")
    c2.page_link("views/manual_entry.py", label="Add one manually", icon="📝", width="stretch")
    st.stop()

# ---- KPI strip
net = net_summary_for_month(df, mk)
total = float(net["net"].sum()) if not net.empty else 0.0
prev_total = float(net_summary_for_month(df, shift_month(mk, -1))["net"].sum() or 0.0)
trend = monthly_trend(df, 6)
spark = trend["net"].tolist() if len(trend) > 1 else None

c1, c2, c3, c4 = st.columns(4)
delta = None
if prev_total > 0:
    delta = f"{(total - prev_total) / prev_total * 100:+.0f}% vs last month"
c1.metric(f"Net spent · {month_label(mk)}", inr(total), delta, delta_color="inverse",
          chart_data=spark, chart_type="area")
if not net.empty and net.iloc[0]["net"] > 0:
    top = net.iloc[0]
    c2.metric("Top category", f"{theme.cat_emoji(top['category'])} {top['category']}", inr(top["net"]),
              delta_color="off")
else:
    c2.metric("Top category", "—")
c3.metric("Awaiting review", pending, "Tap Review to clear" if pending else "All clear", delta_color="off")
budgets = load_budgets()
if budgets:
    bs = budget_status(budgets, df, mk)
    over = int((bs["pct"] >= 100).sum())
    near = int(((bs["pct"] >= 80) & (bs["pct"] < 100)).sum())
    c4.metric("Budgets", f"{len(bs) - over - near}/{len(bs)} on track",
              f"{over} over · {near} close" if (over or near) else "Nice and steady", delta_color="off")
    if over == 0 and near == 0 and st.session_state.get("_budget_cel") != mk:
        st.session_state["_budget_cel"] = mk
        st.balloons()
else:
    c4.metric("Budgets", "None set", "Add some on Budgets", delta_color="off")

# ---- highlights
lines = headline_insights(df, mk)
if lines:
    theme.section("Highlights", "what stands out this month")
    theme.insight_cards(lines[:3])

# ---- recent activity + quick actions
left, right = st.columns([1.5, 1], gap="large")
with left:
    theme.section("Recent activity")
    with theme.card("recent"):
        theme.activity_list(recent_transactions(df, 8))
with right:
    theme.section("Quick actions")
    for it in nav.PAGES:
        if it["key"] in ("upload", "review", "manual", "dashboard", "yearly", "insights", "fun"):
            st.page_link(it["path"], label=f"{it['title']} — {it['desc']}", icon=it["icon"], width="stretch")
    quote, who = theme.day_pick(theme.QUOTES)
    theme.md_html(f'<div class="sb-tip" style="margin-top:1rem">“{theme.esc(quote)}”'
                  f'<br><span style="color:var(--faint)">— {theme.esc(who)}</span></div>')

theme.count_up()

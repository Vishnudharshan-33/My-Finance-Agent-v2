"""Look & feel for the whole app: ONE dark theme (there is no light mode), the login gate, the
branded sidebar, and the small HTML/CSS building blocks the pages share (page headers, hero,
rank lists, budget bars, activity rows, chart styling).

app.py calls setup() -> gate() -> render_sidebar() once per run; pages only use the helpers."""
from __future__ import annotations

import hmac
import html as _html

import pandas as pd
import streamlit as st

from lib.config import cat_emoji, inr, inr_short, month_key, month_label, now_ist
from lib.summary import (
    budget_status, load_all_transactions, load_budgets, monthly_trend, net_summary_for_month, pending_count,
)

APP_NAME = "Expense Tracker"
PAGE_ICON = "💸"
USER_NAME = "Vish"  # shown in greetings - change if you ever share this app

TIPS = [
    "Review small expenses weekly — they add up faster than big ones.",
    "Reimbursements count in the month the money actually lands, not when you spent.",
    "Budgets work best as guardrails, not punishments.",
    "Categorizing right away takes 2 seconds. Batching it later takes 20 minutes.",
    "Small, consistent investments beat big, occasional ones.",
    "Unusual merchant name? Tag it once — the app remembers for next time.",
    "The best budget is the one you actually look at.",
    "Pay yourself first: move money to Investment on salary day.",
]

QUOTES = [
    ("Do not save what is left after spending; spend what is left after saving.", "Warren Buffett"),
    ("A budget is telling your money where to go instead of wondering where it went.", "Dave Ramsey"),
    ("Beware of little expenses; a small leak will sink a great ship.", "Benjamin Franklin"),
    ("The best time to start tracking was last year. The second best is today.", "Anon"),
    ("It's not your salary that makes you rich, it's your spending habits.", "Charles A. Jaffe"),
    ("Wealth consists not in having great possessions, but in having few wants.", "Epictetus"),
    ("Every rupee you track is a rupee you can direct.", "Anon"),
]

# Month -> (decorative emoji, one-line seasonal nudge)
SEASON = {
    1: ("🎆", "Fresh year, fresh ledger."),
    2: ("💝", "Gifts and dinners add up — keep an eye on Dining."),
    3: ("🎨", "Financial year-end: a good month to check your investments."),
    4: ("🌸", "New financial year — a perfect time to reset your budgets."),
    5: ("☀️", "Summer travel season: watch the Travel category."),
    6: ("🌧️", "Monsoon mood. Cozy nights in cost less than nights out."),
    7: ("⛈️", "Mid-year check-in: how are your budgets holding up?"),
    8: ("🇮🇳", "Independence month — be free of impulse buys."),
    9: ("🪔", "Festive season is near: plan Shopping & Travel early."),
    10: ("🎇", "Festival spending ahead — set a limit before you shop."),
    11: ("🛍️", "Sale season: needs first, wants second."),
    12: ("🎄", "Festive-season spending is real — keep an eye on gifts and travel."),
}

PALETTE = ["#34d399", "#60a5fa", "#f59e0b", "#f472b6", "#a78bfa", "#fb7185", "#2dd4bf", "#94a3b8"]

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Sora:wght@600;700;800&display=swap');

:root {
  --bg:#0a0f1e; --panel:#101a30; --panel2:#0d1629; --line:#1d2a47; --line2:#2a3a5e;
  --text:#e6edf7; --muted:#8c9bb8; --faint:#5f6f8f;
  --accent:#34d399; --accent2:#60a5fa; --amber:#fbbf24; --rose:#fb7185; --violet:#a78bfa;
  --radius:16px;
  --font-body:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
  --font-display:'Sora','Inter',sans-serif;
  color-scheme: dark;
}

/* ---------- canvas: deep navy, soft colour glows, faint dot grid ---------- */
.stApp {
  background:
    radial-gradient(900px 480px at var(--ax1, 8%) var(--ay1, -8%), rgba(52,211,153,.12), transparent 60%),
    radial-gradient(900px 520px at var(--ax2, 100%) var(--ay2, 0%), rgba(96,165,250,.11), transparent 60%),
    radial-gradient(700px 420px at var(--ax3, 50%) var(--ay3, 115%), rgba(167,139,250,.09), transparent 60%),
    var(--bg) !important;
  background-attachment: fixed !important;
  animation: aurora 26s ease-in-out infinite alternate;
}
[data-testid="stAppViewContainer"] {
  background-color: transparent !important;
  background-image: radial-gradient(rgba(148,163,184,.075) 1px, transparent 1px) !important;
  background-size: 24px 24px !important;
}
[data-testid="stHeader"] { background: transparent !important; }
#MainMenu, footer, [data-testid="stMainMenu"], [data-testid="stAppDeployButton"],
[data-testid="stDecoration"] { display: none !important; }
.block-container, [data-testid="stMainBlockContainer"] {
  padding: 2.2rem 2.4rem 5rem !important; max-width: 1320px !important; margin: 0 auto;
}
@media (max-width: 640px) {
  .block-container, [data-testid="stMainBlockContainer"] { padding: 1.2rem 1rem 4rem !important; }
}
::selection { background: rgba(52,211,153,.35); }
::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-thumb { background: #1e2b4a; border-radius: 10px; border: 2px solid var(--bg); }
::-webkit-scrollbar-track { background: transparent; }

/* ---------- type (icon fonts are deliberately left alone) ---------- */
.stApp, .stApp :where(p, li, label, a, button, input, textarea, select, td, th, caption) {
  font-family: var(--font-body) !important;
}
.stApp :where(h1, h2, h3, h4, h5, h6) {
  font-family: var(--font-display) !important; letter-spacing: -.015em; color: var(--text);
}
[data-testid="stMetricValue"] {
  font-family: var(--font-display) !important; font-weight: 700 !important; letter-spacing: -.02em;
  font-variant-numeric: tabular-nums; color: #f4f8ff;
}
[data-testid="stMetricLabel"] { font-family: var(--font-body) !important; color: var(--muted) !important; font-weight: 500; }

/* ---------- metrics = KPI cards ---------- */
[data-testid="stMetric"] {
  position: relative; overflow: hidden;
  background: linear-gradient(160deg, var(--panel) 0%, var(--panel2) 100%);
  border: 1px solid var(--line); border-radius: var(--radius); padding: 1.05rem 1.2rem;
  box-shadow: 0 12px 32px -20px rgba(0,0,0,.9);
  transition: transform .18s ease, border-color .18s ease;
}
[data-testid="stMetric"]::before {
  content: ""; position: absolute; inset: 0 0 auto 0; height: 3px;
  background: linear-gradient(90deg, var(--accent), var(--accent2)); opacity: .9;
}
[data-testid="stMetric"]:hover { transform: translateY(-2px); border-color: var(--line2); }

/* ---------- keyed containers (see theme.card) = panels ---------- */
[class*="st-key-card"] {
  background: linear-gradient(160deg, var(--panel) 0%, var(--panel2) 100%);
  border: 1px solid var(--line); border-radius: var(--radius); padding: 1.1rem 1.25rem;
  box-shadow: 0 12px 32px -22px rgba(0,0,0,.9);
}
div[data-testid="stForm"] {
  background: linear-gradient(160deg, var(--panel) 0%, var(--panel2) 100%);
  border: 1px solid var(--line); border-radius: var(--radius); padding: 1.3rem;
}

/* ---------- widgets ---------- */
.stButton button, [data-testid="stButton"] button, .stFormSubmitButton button,
[data-testid="stFormSubmitButton"] button, .stDownloadButton button, [data-testid="stDownloadButton"] button {
  border-radius: 12px; font-weight: 600; border: 1px solid var(--line2);
  transition: transform .15s ease, box-shadow .15s ease, border-color .15s ease;
}
.stButton button:hover, [data-testid="stButton"] button:hover { transform: translateY(-1px); border-color: var(--accent); }
.stButton button[kind="primary"], [data-testid="stButton"] button[kind="primary"],
.stFormSubmitButton button[kind="primaryFormSubmit"], [data-testid="stFormSubmitButton"] button[kind="primaryFormSubmit"],
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(135deg, #34d399, #22c1a0) !important; color: #04261c !important;
  border: 0 !important; box-shadow: 0 10px 24px -12px rgba(52,211,153,.75);
}
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {
  border-radius: 12px !important; background-color: #0c1529 !important; border-color: var(--line) !important;
}
[data-testid="stExpander"] details {
  border-radius: 14px; border: 1px solid var(--line); background: rgba(16,26,48,.55);
}
[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 14px; overflow: hidden; }
[data-testid="stAlert"] { border-radius: 14px; }
[data-testid="stPlotlyChart"] { border-radius: 14px; }
[data-baseweb="tab-list"] {
  gap: .35rem; background: rgba(16,26,48,.6); padding: .3rem; border-radius: 13px;
  border: 1px solid var(--line); width: fit-content; max-width: 100%;
}
button[data-baseweb="tab"] { border-radius: 10px; padding: .35rem .95rem; height: auto; background: transparent; color: var(--muted); }
button[data-baseweb="tab"][aria-selected="true"] { background: rgba(52,211,153,.15); color: var(--text); }
[data-baseweb="tab-highlight"], [data-baseweb="tab-border"] { display: none !important; }
hr { margin: 1.2rem 0; border-color: var(--line); }

/* ---------- mobile: let column rows wrap instead of squishing ---------- */
@media (max-width: 680px) {
  [data-testid="stHorizontalBlock"] { flex-wrap: wrap !important; row-gap: .7rem !important; }
  [data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
    flex: 1 1 150px !important; min-width: 150px !important; width: auto !important;
  }
  .ph-title { font-size: 1.5rem !important; }
  .ph-icon { width: 44px !important; height: 44px !important; font-size: 1.25rem !important; }
  .stat-big { font-size: 1.9rem !important; }
}

/* ---------- page header & section titles ---------- */
.page-head { display: flex; align-items: center; gap: 1rem; margin: .2rem 0 1.5rem; }
.ph-icon {
  width: 54px; height: 54px; border-radius: 16px; display: grid; place-items: center; font-size: 1.6rem; flex: none;
  background: linear-gradient(135deg, rgba(52,211,153,.22), rgba(96,165,250,.18));
  border: 1px solid rgba(52,211,153,.3); box-shadow: 0 14px 30px -14px rgba(52,211,153,.6);
}
.ph-title {
  font-family: var(--font-display); font-weight: 700; font-size: 1.9rem; line-height: 1.1; letter-spacing: -.02em;
  background: linear-gradient(90deg, #f1f5f9, #a7f3d0); -webkit-background-clip: text; background-clip: text;
  -webkit-text-fill-color: transparent;
}
.ph-sub { color: var(--muted); font-size: .95rem; margin-top: .3rem; }
.sec { display: flex; align-items: baseline; gap: .6rem; margin: 1.7rem 0 .7rem; }
.sec-t { font-family: var(--font-display); font-weight: 700; font-size: 1.12rem; color: var(--text); white-space: nowrap; }
.sec-s { color: var(--muted); font-size: .85rem; }
.sec::after { content: ""; flex: 1; height: 1px; background: linear-gradient(90deg, var(--line), transparent); align-self: center; margin-left: .5rem; }

/* ---------- chips ---------- */
.chip {
  display: inline-flex; align-items: center; gap: .35rem; padding: .26rem .7rem; border-radius: 999px;
  font-size: .78rem; font-weight: 600; background: rgba(148,163,184,.12); border: 1px solid rgba(148,163,184,.2); color: #cbd5e1;
}
.chip.ok   { background: rgba(52,211,153,.12);  border-color: rgba(52,211,153,.35);  color: #6ee7b7; }
.chip.warn { background: rgba(251,191,36,.12);  border-color: rgba(251,191,36,.35);  color: #fcd34d; }
.chip.bad  { background: rgba(251,113,133,.12); border-color: rgba(251,113,133,.35); color: #fda4af; }
.chip.info { background: rgba(96,165,250,.12);  border-color: rgba(96,165,250,.35);  color: #93c5fd; }

/* ---------- main-area action links (empty states, quick actions) ---------- */
[data-testid="stMainBlockContainer"] [data-testid="stPageLink"] a {
  display: flex; align-items: center; gap: .65rem; justify-content: flex-start;
  padding: .85rem 1.05rem; border-radius: 14px; border: 1px solid var(--line);
  background: linear-gradient(160deg, var(--panel) 0%, var(--panel2) 100%);
  color: var(--text) !important; text-decoration: none !important; font-weight: 600;
  box-shadow: 0 10px 26px -18px rgba(0,0,0,.9);
  transition: transform .15s ease, border-color .15s ease;
}
[data-testid="stMainBlockContainer"] [data-testid="stPageLink"] a:hover {
  transform: translateY(-2px); border-color: var(--accent);
}
[data-testid="stMainBlockContainer"] [data-testid="stPageLink"] a p { font-size: .95rem; }

/* ---------- hero (Home) ---------- */
.hero {
  position: relative; overflow: hidden; border-radius: 22px; padding: 1.9rem 2.1rem; margin-bottom: 1.5rem;
  background:
    radial-gradient(600px 240px at 92% 0%, rgba(96,165,250,.24), transparent 70%),
    radial-gradient(520px 260px at 0% 100%, rgba(52,211,153,.22), transparent 70%),
    linear-gradient(135deg, #11213d, #0c1730);
  border: 1px solid rgba(96,165,250,.26); box-shadow: 0 26px 60px -32px rgba(52,211,153,.4);
}
.hero-eyebrow { font-size: .72rem; letter-spacing: .16em; text-transform: uppercase; color: #7dd3b8; font-weight: 700; }
.hero-title { font-family: var(--font-display); font-weight: 800; font-size: 2.15rem; line-height: 1.15; letter-spacing: -.025em; margin: .45rem 0 .5rem; color: #f4f8ff; position: relative; z-index: 1; }
.hero-title b { background: linear-gradient(90deg, #34d399, #60a5fa); -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; }
.hero-sub { color: #b6c4de; max-width: 560px; font-size: 1rem; position: relative; z-index: 1; }
.hero-chips { display: flex; gap: .5rem; flex-wrap: wrap; margin-top: 1.1rem; position: relative; z-index: 1; }
.coin { position: absolute; opacity: .92; animation: bob 6s ease-in-out infinite; filter: drop-shadow(0 8px 14px rgba(0,0,0,.45)); user-select: none; }
.coin.c1 { right: 6%;  top: 14%;  font-size: 2.2rem; }
.coin.c2 { right: 17%; top: 52%;  font-size: 1.5rem; animation-delay: -2s; }
.coin.c3 { right: 28%; top: 18%;  font-size: 1.2rem; animation-delay: -4s; }
.coin.c4 { right: 9%;  bottom: 8%; font-size: 1.7rem; animation-delay: -1s; }
@keyframes bob { 0%,100% { transform: translateY(0) rotate(-6deg); } 50% { transform: translateY(-14px) rotate(8deg); } }
@media (max-width: 720px) { .coin.c2, .coin.c3 { display: none; } .hero-title { font-size: 1.7rem; } }
@media (prefers-reduced-motion: reduce) { .coin { animation: none; } }

/* ---------- insight pills ---------- */
.insight {
  display: flex; gap: .8rem; align-items: flex-start; padding: .8rem 1rem; border-radius: 14px; height: 100%;
  background: rgba(16,26,48,.7); border: 1px solid var(--line); color: #d5deee; font-size: .92rem; line-height: 1.45;
}
.insight .ie { font-size: 1.35rem; line-height: 1.2; }
.insight b { color: #fff; }

/* ---------- rank list (top merchants etc.) ---------- */
.rank-row { display: flex; gap: .85rem; align-items: center; padding: .55rem 0; }
.rank-n { width: 2rem; text-align: center; font-family: var(--font-display); font-weight: 700; color: var(--faint); font-size: .95rem; flex: none; }
.rank-body { flex: 1; min-width: 0; }
.rank-top { display: flex; justify-content: space-between; gap: .8rem; align-items: baseline; }
.rank-name { font-weight: 600; color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rank-amt { font-family: var(--font-display); font-weight: 700; font-variant-numeric: tabular-nums; color: #f4f8ff; white-space: nowrap; }
.rank-meta { color: var(--muted); font-size: .78rem; margin-top: .15rem; }

/* ---------- bars (budgets, rank bars, level) ---------- */
.bar { height: 9px; border-radius: 99px; background: #16223d; overflow: hidden; margin-top: .35rem; }
.bar > span { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #34d399, #60a5fa); transition: width .6s ease; }
.bar.warn > span { background: linear-gradient(90deg, #fbbf24, #fb923c); }
.bar.bad > span  { background: linear-gradient(90deg, #fb7185, #f43f5e); }
.bud { margin: .15rem 0 1rem; }
.bud-top { display: flex; justify-content: space-between; align-items: baseline; gap: .6rem; }
.bud-name { font-weight: 600; }
.bud-nums { color: var(--muted); font-size: .85rem; font-variant-numeric: tabular-nums; }
.bud-nums b { color: var(--text); }

/* ---------- activity feed ---------- */
.act { display: flex; align-items: center; gap: .85rem; padding: .6rem .1rem; border-bottom: 1px solid rgba(29,42,71,.7); }
.act:last-child { border-bottom: 0; }
.act-ico { width: 40px; height: 40px; border-radius: 13px; display: grid; place-items: center; font-size: 1.15rem; flex: none; background: rgba(148,163,184,.1); }
.act-main { flex: 1; min-width: 0; }
.act-name { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.act-meta { color: var(--muted); font-size: .78rem; }
.act-amt { font-family: var(--font-display); font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
.act-amt.in { color: #6ee7b7; }

/* ---------- empty state / login / badges ---------- */
.empty { text-align: center; padding: 2.4rem 1rem; color: var(--muted); }
.empty .e-ico { font-size: 2.4rem; margin-bottom: .4rem; }
.empty .e-t { font-family: var(--font-display); font-weight: 700; color: var(--text); font-size: 1.1rem; }
.login-brand { text-align: center; margin: 12vh 0 1.4rem; }
.login-brand .logo { width: 64px; height: 64px; font-size: 1.9rem; margin: 0 auto .9rem; }
.login-brand .name { font-family: var(--font-display); font-weight: 800; font-size: 1.7rem; letter-spacing: -.02em; }
.login-brand .tag { color: var(--muted); margin-top: .25rem; }
.badge-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(215px, 1fr)); gap: .8rem; }
.badge-card {
  --tier: 148,163,184; display: flex; flex-direction: column; padding: .9rem 1rem; border-radius: 16px;
  border: 1px solid var(--line); background: rgba(16,26,48,.7);
}
.badge-card.t-bronze { --tier: 224,164,108; }
.badge-card.t-silver { --tier: 203,213,225; }
.badge-card.t-gold   { --tier: 251,191,36; }
.badge-card.on {
  border-color: rgba(var(--tier), .55);
  background: linear-gradient(160deg, rgba(var(--tier), .14), rgba(16,26,48,.75));
  box-shadow: 0 14px 30px -20px rgba(var(--tier), .7);
}
.badge-card.off { background: rgba(13,22,41,.6); }
.badge-card.off .b-ico { filter: grayscale(1); opacity: .45; }
.badge-card.off .b-t { color: #aab6cf; }
.badge-card .b-top { display: flex; justify-content: space-between; align-items: center; gap: .5rem; }
.badge-card .b-ico { font-size: 1.8rem; line-height: 1.2; }
.badge-card .b-tier {
  font-size: .64rem; font-weight: 800; letter-spacing: .12em; text-transform: uppercase;
  padding: .12rem .5rem; border-radius: 99px; color: rgb(var(--tier)); border: 1px solid rgba(var(--tier), .4);
  background: rgba(var(--tier), .1);
}
.badge-card .b-t { font-family: var(--font-display); font-weight: 700; margin-top: .25rem; }
.badge-card .b-d { color: var(--muted); font-size: .82rem; margin-top: .15rem; line-height: 1.35; }
.badge-card .b-p { color: var(--faint); font-size: .74rem; margin-top: .3rem; font-variant-numeric: tabular-nums; }
.badge-card .b-done { color: #6ee7b7; font-size: .74rem; font-weight: 700; margin-top: .5rem; }
.badge-card .bar { margin-top: auto; }
.badge-card .b-d + .bar { margin-top: .7rem; }
.stat-big { font-family: var(--font-display); font-weight: 800; font-size: 2.4rem; letter-spacing: -.03em; line-height: 1.1; }
.stat-cap { color: var(--muted); font-size: .85rem; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0c1428 0%, #080d1b 100%) !important; border-right: 1px solid var(--line);
}
/* The sidebar is taller than most laptop screens. Without these rules Streamlit's flex column SHRINKS
   every item to fit, so items paint over each other. Keep each item at its natural height and let the
   sidebar scroll instead. */
[data-testid="stSidebar"] [data-testid="stSidebarContent"] { overflow-y: auto !important; overflow-x: hidden !important; }
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] { padding-bottom: 1.5rem !important; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: .3rem !important; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > * {
  flex: 0 0 auto !important; height: auto !important; min-height: 0 !important; overflow: visible !important;
}
.logo {
  width: 44px; height: 44px; border-radius: 14px; display: grid; place-items: center; flex: none;
  font-family: var(--font-display); font-weight: 800; font-size: 1.35rem; color: #04261c;
  background: linear-gradient(135deg, #34d399, #60a5fa); box-shadow: 0 12px 26px -10px rgba(52,211,153,.75);
}
.sb-brand { display: flex; align-items: center; gap: .8rem; margin: -2.2rem 0 1.1rem; pointer-events: none; }
.sb-name { font-family: var(--font-display); font-weight: 800; font-size: 1.12rem; letter-spacing: -.02em; line-height: 1.1; }
.sb-sub { color: var(--muted); font-size: .78rem; margin-top: .15rem; }
.sb-section { font-size: .67rem; line-height: 1.2; letter-spacing: .15em; text-transform: uppercase; color: var(--faint); font-weight: 700; margin: 1.1rem .35rem .4rem; }
/* in the sidebar use padding (not margins, which can collapse) so the first link never touches its header */
[data-testid="stSidebar"] .sb-section { margin: 0 .35rem; padding: 1rem 0 .65rem; }
.nav-pill {
  box-sizing: border-box; width: 100%; min-height: 2.6rem;
  display: flex; align-items: center; gap: .7rem; padding: .56rem .8rem; border-radius: 12px;
  font-weight: 600; font-size: .95rem; color: var(--text);
  background: linear-gradient(90deg, rgba(52,211,153,.2), rgba(96,165,250,.1));
  border: 1px solid rgba(52,211,153,.38); box-shadow: 0 10px 22px -14px rgba(52,211,153,.6);
}
.nav-pill .ico { width: 1.4rem; text-align: center; }
.nav-pill .nb { margin-left: auto; background: #fbbf24; color: #2b1d00; font-size: .72rem; font-weight: 800; border-radius: 99px; padding: .05rem .5rem; }
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"], [data-testid="stSidebar"] [data-testid="stPageLink"] a {
  box-sizing: border-box; width: 100%; min-height: 2.6rem;
  display: flex; align-items: center; gap: .7rem; padding: .56rem .8rem; border-radius: 12px;
  color: var(--muted) !important; text-decoration: none !important; border: 1px solid transparent;
  transition: background .15s ease, color .15s ease, transform .15s ease, border-color .15s ease;
}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"]:hover, [data-testid="stSidebar"] [data-testid="stPageLink"] a:hover {
  background: rgba(52,211,153,.08); color: var(--text) !important; border-color: rgba(52,211,153,.2); transform: translateX(2px);
}
[data-testid="stSidebar"] [data-testid="stPageLink-NavLink"] p, [data-testid="stSidebar"] [data-testid="stPageLink"] a p { font-size: .95rem; font-weight: 500; }
.sb-card {
  margin-top: 1.2rem; padding: .95rem 1rem; border-radius: 16px;
  background: linear-gradient(160deg, rgba(52,211,153,.11), rgba(96,165,250,.06)); border: 1px solid rgba(52,211,153,.24);
}
.sb-row { display: flex; justify-content: space-between; align-items: center; gap: .5rem; }
.sb-k { font-size: .68rem; letter-spacing: .14em; text-transform: uppercase; color: #7dd3b8; font-weight: 700; }
.sb-big { font-family: var(--font-display); font-weight: 800; font-size: 1.65rem; letter-spacing: -.03em; margin-top: .35rem; font-variant-numeric: tabular-nums; }
.sb-cap { color: var(--muted); font-size: .78rem; }
.sb-tip {
  margin-top: .9rem; padding: .75rem .9rem; border-radius: 14px; font-size: .8rem; line-height: 1.45; color: #cbd5e1;
  background: rgba(16,26,48,.7); border: 1px solid var(--line); border-left: 3px solid var(--accent);
}
.sb-foot { margin: 1rem .2rem .2rem; color: var(--faint); font-size: .72rem; }
[data-testid="stSidebar"] .st-key-signout { margin-top: .9rem; }
[data-testid="stSidebar"] .st-key-signout button {
  width: 100%; justify-content: flex-start; padding: .5rem .8rem; border-radius: 12px;
  border: 1px solid var(--line2); color: var(--muted); background: rgba(16,26,48,.5);
}
[data-testid="stSidebar"] .st-key-signout button:hover { color: var(--text); border-color: var(--accent); }

/* =====================================================================
   MOTION: every animation below is decorative and switched off for
   people who prefer reduced motion (see the last media query).
   ===================================================================== */
@property --ax1 { syntax: '<percentage>'; inherits: false; initial-value: 8%; }
@property --ay1 { syntax: '<percentage>'; inherits: false; initial-value: -8%; }
@property --ax2 { syntax: '<percentage>'; inherits: false; initial-value: 100%; }
@property --ay2 { syntax: '<percentage>'; inherits: false; initial-value: 0%; }
@property --ax3 { syntax: '<percentage>'; inherits: false; initial-value: 50%; }
@property --ay3 { syntax: '<percentage>'; inherits: false; initial-value: 115%; }
@keyframes aurora { to { --ax1: 32%; --ay1: 8%; --ax2: 76%; --ay2: 16%; --ax3: 64%; --ay3: 92%; } }
@keyframes fadeUp { from { opacity: 0; transform: translateY(16px); } }
@keyframes slideIn { from { opacity: 0; transform: translateX(-14px); } }
@keyframes popIn { from { opacity: 0; transform: scale(.94); } }
@keyframes growBar { from { transform: scaleX(0); } }
@keyframes gradShift { to { background-position: 200% center; } }
@keyframes shine { 0% { left: -60%; } 55%, 100% { left: 140%; } }
@keyframes glow {
  0%, 100% { box-shadow: 0 12px 26px -10px rgba(52,211,153,.55); }
  50% { box-shadow: 0 12px 34px -6px rgba(96,165,250,.85); }
}
@keyframes floaty { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-6px); } }
@keyframes ping { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.18); } }

/* page content glides in, one block after another */
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > * {
  animation: fadeUp .6s cubic-bezier(.2,.7,.2,1) backwards;
}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(2) { animation-delay: .06s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(3) { animation-delay: .12s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(4) { animation-delay: .18s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(5) { animation-delay: .24s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(6) { animation-delay: .30s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(7) { animation-delay: .36s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(8) { animation-delay: .42s; }
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] > *:nth-child(n+9) { animation-delay: .48s; }

/* sidebar items slide in on load */
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > * { animation: slideIn .5s ease backwards; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(2) { animation-delay: .04s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(3) { animation-delay: .08s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(4) { animation-delay: .12s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(5) { animation-delay: .16s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(6) { animation-delay: .20s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(7) { animation-delay: .24s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(8) { animation-delay: .28s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(9) { animation-delay: .32s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(10) { animation-delay: .36s; }
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] > *:nth-child(n+11) { animation-delay: .40s; }

/* KPI cards pop in, with a flowing accent line on top */
[data-testid="stMetric"] { animation: popIn .6s cubic-bezier(.2,.8,.2,1) backwards; }
[data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"] { animation-delay: .08s; }
[data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"] { animation-delay: .16s; }
[data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"] { animation-delay: .24s; }
[data-testid="stMetric"]::before {
  background: linear-gradient(90deg, var(--accent), var(--accent2), var(--accent));
  background-size: 200% 100%; animation: gradShift 6s linear infinite;
}
[data-testid="stMetric"]:hover { box-shadow: 0 18px 38px -22px rgba(52,211,153,.55); }

/* cards: soft glow on hover */
[class*="st-key-card"] { transition: border-color .25s ease, box-shadow .25s ease; }
[class*="st-key-card"]:hover { border-color: rgba(52,211,153,.32); box-shadow: 0 18px 40px -22px rgba(52,211,153,.4); }

/* bars grow from zero; lists and tiles slide in one after another */
.bar > span { transform-origin: left center; animation: growBar 1.1s cubic-bezier(.2,.8,.2,1) .15s backwards; }
.rank-row, .act, .bud { animation: slideIn .5s ease backwards; }
.rank-row:nth-child(2), .act:nth-child(2), .bud:nth-child(2) { animation-delay: .07s; }
.rank-row:nth-child(3), .act:nth-child(3), .bud:nth-child(3) { animation-delay: .14s; }
.rank-row:nth-child(4), .act:nth-child(4), .bud:nth-child(4) { animation-delay: .21s; }
.rank-row:nth-child(5), .act:nth-child(5), .bud:nth-child(5) { animation-delay: .28s; }
.rank-row:nth-child(6), .act:nth-child(6), .bud:nth-child(6) { animation-delay: .35s; }
.rank-row:nth-child(7), .act:nth-child(7), .bud:nth-child(7) { animation-delay: .42s; }
.rank-row:nth-child(n+8), .act:nth-child(n+8), .bud:nth-child(n+8) { animation-delay: .49s; }
.insight, .badge-card { animation: popIn .55s cubic-bezier(.2,.8,.2,1) backwards; transition: transform .2s ease, border-color .2s ease; }
[data-testid="stColumn"]:nth-child(2) .insight, [data-testid="stColumn"]:nth-child(2) .badge-card { animation-delay: .08s; }
[data-testid="stColumn"]:nth-child(3) .insight, [data-testid="stColumn"]:nth-child(3) .badge-card { animation-delay: .16s; }
[data-testid="stColumn"]:nth-child(4) .insight, [data-testid="stColumn"]:nth-child(4) .badge-card { animation-delay: .24s; }
.insight:hover, .badge-card.on:hover { transform: translateY(-3px); border-color: rgba(52,211,153,.4); }
.badge-card.on .b-ico { display: inline-block; animation: floaty 3.2s ease-in-out infinite; }

/* shimmering headings and big numbers */
.ph-title {
  background-image: linear-gradient(90deg, #f1f5f9, #a7f3d0, #93c5fd, #a7f3d0, #f1f5f9);
  background-size: 200% auto; animation: gradShift 10s linear infinite;
}
.hero-title b {
  background-image: linear-gradient(90deg, #34d399, #60a5fa, #a78bfa, #60a5fa, #34d399);
  background-size: 200% auto; animation: gradShift 8s linear infinite;
}
.stat-big {
  background: linear-gradient(90deg, #f4f8ff, #6ee7b7, #93c5fd, #6ee7b7, #f4f8ff); background-size: 200% auto;
  -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent;
  animation: gradShift 8s linear infinite;
}
.ph-icon { animation: glow 4s ease-in-out infinite; }

/* hero: light sweep; logo: breathing glow; empty-state icon floats */
.hero::after {
  content: ""; position: absolute; top: 0; left: -60%; width: 38%; height: 100%; pointer-events: none;
  background: linear-gradient(100deg, transparent, rgba(255,255,255,.07), transparent);
  transform: skewX(-20deg); animation: shine 8s ease-in-out infinite;
}
.logo { animation: glow 3.8s ease-in-out infinite; }
.empty .e-ico { display: inline-block; animation: floaty 3s ease-in-out infinite; }
.nav-pill .nb { animation: ping 2.2s ease-in-out infinite; }
.chip { animation: popIn .5s ease backwards .2s; }

/* tactile buttons */
.stButton button:active, [data-testid="stButton"] button:active, .stFormSubmitButton button:active { transform: scale(.97); }
[data-testid="stMainBlockContainer"] [data-testid="stPageLink"] a:active { transform: scale(.98); }

/* ---------- skeleton loaders ---------- */
.skel-bar {
  border-radius: var(--radius); background: linear-gradient(90deg, var(--panel) 25%, var(--panel2) 37%, var(--panel) 63%);
  background-size: 400% 100%; animation: skelShine 1.4s ease infinite;
}
@keyframes skelShine { 0% { background-position: 100% 0; } 100% { background-position: 0 0; } }

/* ---------- mobile swipeable rows ---------- */
@media (max-width: 680px) {
  .badge-grid { display: flex !important; overflow-x: auto; scroll-snap-type: x mandatory; gap: .7rem; padding-bottom: .3rem; }
  .badge-grid .badge-card { scroll-snap-align: start; min-width: 78%; }
}

/* ---------- money mood chip ---------- */
.mood { display:inline-flex; align-items:center; gap:.4rem; font-weight:700; }
.mood .me { font-size:1.3rem; animation: floaty 3s ease-in-out infinite; }

@media (max-width: 680px) { .stApp { animation: none; } }
@media (prefers-reduced-motion: reduce) {
  .stApp, .stApp *, .stApp *::before, .stApp *::after { animation: none !important; transition: none !important; }
}
</style>
"""


# --------------------------------------------------------------------------- tiny helpers
def esc(x) -> str:
    return _html.escape(str(x), quote=True)


def flat(s: str) -> str:
    """Collapse an indented multi-line HTML snippet to one line. Markdown treats 4+ leading
    spaces (or a blank line) as a code block, so every HTML snippet goes through this."""
    return "".join(line.strip() for line in s.splitlines())


def md_html(s: str) -> None:
    st.markdown(flat(s), unsafe_allow_html=True)


def day_pick(items: list, salt: int = 0):
    """Same item all day, a different one tomorrow (IST)."""
    return items[(now_ist().date().toordinal() + salt) % len(items)]


def greeting() -> str:
    h = now_ist().hour
    if h < 5:
        return "Burning the midnight oil"
    if h < 12:
        return "Good morning"
    if h < 17:
        return "Good afternoon"
    if h < 21:
        return "Good evening"
    return "Good night"


def season() -> tuple[str, str]:
    return SEASON[now_ist().month]


# --------------------------------------------------------------------------- app shell
def setup() -> None:
    """First Streamlit call of every run (app.py): page config + the one dark stylesheet."""
    st.set_page_config(page_title=APP_NAME, page_icon=PAGE_ICON, layout="wide",
                       initial_sidebar_state="expanded")
    st.markdown(_CSS, unsafe_allow_html=True)


def gate() -> None:
    """Password gate for the WHOLE app. Because every page is run through app.py's router,
    there is no way to reach a page by URL without passing this first."""
    try:
        pw = st.secrets.get("APP_PASSWORD")
    except Exception:  # no secrets file at all -> run open (same as before)
        pw = None
    if not pw or st.session_state.get("authed"):
        return

    st.markdown("<style>[data-testid='stSidebar'], [data-testid='stSidebarCollapsedControl'], "
                "[data-testid='stExpandSidebarButton'] { display: none !important; }</style>",
                unsafe_allow_html=True)
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        md_html(f"""
            <div class="login-brand">
              <div class="logo">₹</div>
              <div class="name">{esc(APP_NAME)}</div>
              <div class="tag">Your money, tracked and understood.</div>
            </div>""")
        with st.form("login", border=False):
            entered = st.text_input("Password", type="password", label_visibility="collapsed",
                                    placeholder="Enter password")
            go = st.form_submit_button("Unlock", type="primary", width="stretch")
        if go:
            if entered and hmac.compare_digest(entered.encode(), str(pw).encode()):
                st.session_state["authed"] = True
                st.rerun()
            else:
                st.error("Incorrect password")
    st.stop()


def render_sidebar(current, items: list[dict]) -> None:
    """Brand, grouped navigation with the current page highlighted, a live 'this month' card,
    a daily tip and sign-out. `current` is the page st.navigation() returned."""
    now = now_ist()
    mk = month_key(now)
    try:
        df = load_all_transactions()
        budgets = load_budgets()
        online = True
    except Exception:  # database unreachable: the sidebar must never take the app down
        df, budgets, online = pd.DataFrame(), [], False

    pend = pending_count(df)
    net = net_summary_for_month(df, mk) if not df.empty else pd.DataFrame()
    spent = float(net["net"].sum()) if not net.empty else 0.0
    spark_svg = ""
    if not df.empty:
        tr = monthly_trend(df, 6)
        if len(tr) > 1:
            spark_svg = sparkline_svg(tr["net"].tolist())

    with st.sidebar:
        md_html(f"""
            <div class="sb-brand">
              <div class="logo">₹</div>
              <div>
                <div class="sb-name">{esc(APP_NAME)}</div>
                <div class="sb-sub">Hey {esc(USER_NAME)} · {now.strftime('%a, %d %b')}</div>
              </div>
            </div>""")

        section = None
        for it in items:
            if it["section"] != section:
                section = it["section"]
                md_html(f'<div class="sb-section">{esc(section)}</div>')
            is_review = it["key"] == "review"
            if getattr(current, "title", None) == it["title"]:
                badge = f'<span class="nb">{pend}</span>' if (is_review and pend) else ""
                md_html(f'<div class="nav-pill"><span class="ico">{it["icon"]}</span>'
                        f'<span>{esc(it["title"])}</span>{badge}</div>')
            else:
                label = f'{it["title"]}  ·  {pend}' if (is_review and pend) else it["title"]
                st.page_link(it["page"], label=label, icon=it["icon"], width="stretch")

        # ---- live month card
        chips = []
        if not online:
            chips.append('<span class="chip bad">offline</span>')
        elif pend:
            chips.append(f'<span class="chip warn">{pend} to review</span>')
        elif not df.empty:
            chips.append('<span class="chip ok">all caught up</span>')
        meter = ""
        if budgets and not df.empty:
            bs = budget_status(budgets, df, mk)
            limit = float(bs["limit"].sum()) if not bs.empty else 0.0
            if limit > 0:
                used = float(bs["spent"].sum()) / limit * 100
                cls = "bad" if used >= 100 else "warn" if used >= 80 else ""
                meter = (f'<div class="bar {cls}"><span style="width:{max(min(used, 100), 2):.0f}%"></span></div>'
                         f'<div class="sb-cap" style="margin-top:.35rem">{used:.0f}% of {inr_short(limit)} budgeted</div>')
        md_html(f"""
            <div class="sb-card">
              <div class="sb-row"><span class="sb-k">{esc(month_label(mk))}</span>{''.join(chips)}</div>
              <div class="sb-row"><div class="sb-big">{inr(spent)}</div>{spark_svg}</div>
              <div class="sb-cap">net spent so far</div>
              {meter}
            </div>""")

        md_html(f'<div class="sb-tip">💡 {esc(day_pick(TIPS))}</div>')

        try:
            has_pw = bool(st.secrets.get("APP_PASSWORD"))
        except Exception:
            has_pw = False
        if has_pw:
            if st.button("Sign out", icon=":material/logout:", type="tertiary", key="signout"):
                st.session_state["authed"] = False
                st.rerun()
        md_html('<div class="sb-foot">Expense Tracker v2 · upload-based · ₹0 to run</div>')


# --------------------------------------------------------------------------- page building blocks
def page_header(icon: str, title: str, subtitle: str = "") -> None:
    sub = f'<div class="ph-sub">{esc(subtitle)}</div>' if subtitle else ""
    md_html(f'<div class="page-head"><div class="ph-icon">{icon}</div>'
            f'<div><div class="ph-title">{esc(title)}</div>{sub}</div></div>')


def section(title: str, subtitle: str = "") -> None:
    sub = f'<span class="sec-s">{esc(subtitle)}</span>' if subtitle else ""
    md_html(f'<div class="sec"><span class="sec-t">{esc(title)}</span>{sub}</div>')


def card(name: str):
    """A styled panel. `name` must be unique on the page (it becomes the CSS hook)."""
    return st.container(key=f"card_{name}")


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{esc(text)}</span>'


def hero(title_html: str, subtitle: str, chips: list[str], eyebrow: str = "") -> None:
    """Home banner. title_html may contain <b> for the gradient highlight (escape user text first)."""
    emoji, _ = season()
    md_html(f"""
        <div class="hero">
          <span class="coin c1">🪙</span><span class="coin c2">💸</span>
          <span class="coin c3">✨</span><span class="coin c4">{emoji}</span>
          <div class="hero-eyebrow">{esc(eyebrow)}</div>
          <div class="hero-title">{title_html}</div>
          <div class="hero-sub">{esc(subtitle)}</div>
          <div class="hero-chips">{''.join(chips)}</div>
        </div>""")


def empty_state(icon: str, title: str, text: str = "") -> None:
    md_html(f'<div class="empty"><div class="e-ico">{icon}</div><div class="e-t">{esc(title)}</div>'
            f'<div>{esc(text)}</div></div>')


def insight_cards(lines: list[tuple[str, str]]) -> None:
    """Row of short 'did you know' cards. Text may use **bold** (converted to <b>)."""
    if not lines:
        return
    cols = st.columns(len(lines))
    for col, (emoji, text) in zip(cols, lines):
        body = esc(text)
        parts = body.split("**")
        body = "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))
        with col:
            md_html(f'<div class="insight"><span class="ie">{emoji}</span><span>{body}</span></div>')


def rank_list(rows: list[dict]) -> None:
    """rows: dicts with name, value (display text), pct (0-100 bar length), meta, color."""
    if not rows:
        return
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    out = []
    for i, r in enumerate(rows, 1):
        color = r.get("color", "#34d399")
        meta = f'<div class="rank-meta">{esc(r["meta"])}</div>' if r.get("meta") else ""
        out.append(
            f'<div class="rank-row"><div class="rank-n">{medals.get(i, i)}</div><div class="rank-body">'
            f'<div class="rank-top"><span class="rank-name">{esc(r["name"])}</span>'
            f'<span class="rank-amt">{esc(r["value"])}</span></div>'
            f'<div class="bar"><span style="width:{max(min(float(r["pct"]), 100), 2):.0f}%;background:{color}"></span></div>'
            f'{meta}</div></div>')
    st.markdown("".join(out), unsafe_allow_html=True)


def budget_bars(bs: pd.DataFrame) -> None:
    """Budget progress rows from lib.summary.budget_status()."""
    out = []
    for _, b in bs.sort_values("pct", ascending=False).iterrows():
        pct = float(b["pct"])
        cls = "bad" if pct >= 100 else "warn" if pct >= 80 else ""
        icon = "🚨" if pct >= 100 else "⚠️" if pct >= 80 else "✅"
        out.append(
            f'<div class="bud"><div class="bud-top"><span class="bud-name">{icon} {cat_emoji(b["category"])} {esc(b["category"])}</span>'
            f'<span class="bud-nums"><b>{inr(b["spent"])}</b> of {inr(b["limit"])} · {pct:.0f}%</span></div>'
            f'<div class="bar {cls}"><span style="width:{max(min(pct, 100), 1):.0f}%"></span></div></div>')
    st.markdown("".join(out), unsafe_allow_html=True)


def activity_list(rows: pd.DataFrame) -> None:
    """Recent-transactions feed (rows from insights.recent_transactions)."""
    out = []
    for _, r in rows.iterrows():
        credit = r["direction"] == "credit"
        cat = r["category"] if isinstance(r["category"], str) else None
        ico = cat_emoji(cat) if cat else "❔"
        name = r["merchant"] if isinstance(r["merchant"], str) and r["merchant"].strip() else (cat or "Unknown")
        tag = cat if cat else "needs review"
        sign = "+" if credit else "−"
        out.append(
            f'<div class="act"><div class="act-ico">{ico}</div><div class="act-main">'
            f'<div class="act-name">{esc(name)}</div>'
            f'<div class="act-meta">{r["txn_at"].strftime("%d %b")} · {esc(tag)}</div></div>'
            f'<div class="act-amt {"in" if credit else ""}">{sign}{inr(r["amount"])}</div></div>')
    st.markdown("".join(out), unsafe_allow_html=True)


# --------------------------------------------------------------------------- charts
PLOT_CONFIG = {"displayModeBar": False, "responsive": True}


def style_fig(fig, height: int | None = None):
    """Dark, transparent, consistent look for every Plotly chart."""
    fig.update_layout(
        template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color="#cbd5e1", size=12),
        margin=dict(l=8, r=8, t=24, b=8), colorway=PALETTE, title=None,
        legend=dict(bgcolor="rgba(0,0,0,0)", orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
                    title=None),
        hoverlabel=dict(bgcolor="#0b1326", bordercolor="#2a3a5e",
                        font=dict(family="Inter, sans-serif", size=13, color="#e6edf7")),
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#1d2a47", tickfont=dict(color="#8c9bb8"), title=None)
    fig.update_yaxes(gridcolor="rgba(148,163,184,.12)", zeroline=False, tickfont=dict(color="#8c9bb8"), title=None)
    if height:
        fig.update_layout(height=height)
    return fig


def show_fig(fig, height: int | None = None, key: str | None = None) -> None:
    st.plotly_chart(style_fig(fig, height), width="stretch", theme=None, config=PLOT_CONFIG, key=key)


# --------------------------------------------------------------------------- extra polish
def count_up() -> None:
    """Animates every KPI number (st.metric values, sidebar/stat big numbers) counting up from 0
    on load. Call once near the bottom of a page, after the numbers are already on screen."""
    st.markdown("""<script>
(function(){
  function animate(el){
    if(el.dataset.counted) return; el.dataset.counted="1";
    var raw = el.textContent.trim();
    var m = raw.match(/^([^\d]*)([\d,]+(?:\.\d+)?)(.*)$/);
    if(!m) return;
    var prefix=m[1], suffix=m[3];
    var target=parseFloat(m[2].replace(/,/g,''));
    if(isNaN(target)) return;
    var decimals = m[2].indexOf('.') > -1 ? 2 : 0;
    var dur=700, start=performance.now();
    function frame(t){
      var p=Math.min((t-start)/dur,1);
      var eased=1-Math.pow(1-p,3);
      var val=target*eased;
      el.textContent=prefix+val.toLocaleString('en-IN',{minimumFractionDigits:decimals,maximumFractionDigits:decimals})+suffix;
      if(p<1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }
  setTimeout(function(){
    document.querySelectorAll('[data-testid="stMetricValue"], .sb-big, .stat-big').forEach(animate);
  }, 120);
})();
</script>""", unsafe_allow_html=True)


def money_mood(pct_used: float | None) -> tuple[str, str]:
    """Emoji + short label reflecting how this month's spend compares to budget
    (pct_used = % of total budget spent so far; None when no budgets are set)."""
    if pct_used is None:
        return "🙂", "Tracking steady"
    if pct_used >= 100:
        return "😬", "Over budget"
    if pct_used >= 80:
        return "😅", "Cutting it close"
    if pct_used >= 50:
        return "🙂", "On track"
    return "😎", "Crushing it"


def sparkline_svg(values: list[float], w: int = 72, h: int = 24, color: str = "#34d399") -> str:
    """Tiny inline trend line next to a number - no axes, just the shape."""
    vals = [float(v) for v in values if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1
    step = w / (len(vals) - 1)
    pts = " ".join(f"{i * step:.1f},{h - (v - lo) / rng * h:.1f}" for i, v in enumerate(vals))
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="display:block;flex:none">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round"/></svg>')


def skeleton(height: int = 90, rows: int = 1) -> None:
    """Shimmering placeholder block(s) to show while data is loading."""
    bars = "".join(f'<div class="skel-bar" style="height:{height}px;margin-bottom:.6rem"></div>' for _ in range(rows))
    md_html(f"<div>{bars}</div>")

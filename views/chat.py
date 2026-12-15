"""Chat - ask about your spending in plain English.

Gemini turns the question into a small structured query (dates / category / merchant / grouping),
then pandas answers it from your own transactions. Needs GEMINI_API_KEY in secrets."""
import datetime as dt

import streamlit as st

from lib import theme
from lib.categorize import normalize_category
from lib.config import EXPENSE_CATEGORIES, inr, month_bounds, now_ist
from lib.gemini import gemini_json, has_key
from lib.insights import pretty_name
from lib.summary import load_all_transactions, spend_mask

theme.page_header("💬", "Chat", "Ask about your spending in plain English")

SUGGESTIONS = [
    "How much did I spend this month?",
    "Top merchants last month",
    "What did I spend on dining this week?",
    "Spending by category this month",
]

_today = now_ist().date()
SYSTEM = f"""You are the brain of a personal expense bot (currency INR).
Today is {_today:%A}, {_today.isoformat()}. Weeks start on Monday. Categories: {', '.join(EXPENSE_CATEGORIES)}.
Classify the user's message and reply with JSON only:
{{"action":"query","from":"YYYY-MM-DD","to":"YYYY-MM-DD" (exclusive end),
  "category": one of the categories or null, "merchant": string or null,
  "group_by": "category"|"merchant"|"day"|"none"}}
"this month" means the 1st of this month up to the 1st of next month; "last month" the month before.
or, if it's not a spending question: {{"action":"chat","reply":"short helpful answer"}}"""


def _iso(value) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def run_query(q: dict) -> str:
    df = load_all_transactions()
    if df.empty:
        return "No transactions yet — upload a statement or add one manually first."

    start, end = _iso(q.get("from")), _iso(q.get("to"))
    if not start or not end or end <= start:  # missing / nonsense dates -> this month
        s, e = month_bounds(now_ist().year, now_ist().month)
        start, end = s.date(), e.date()

    allowed = sorted(set(EXPENSE_CATEGORIES) | set(df["category"].dropna().unique()))
    cat = normalize_category(q.get("category"), allowed)

    if cat == "Investment":  # tracked separately, so only included when asked for by name
        mask = (df["direction"] == "debit") & (df["category"] == "Investment")
    else:
        mask = spend_mask(df)
        if cat:
            mask &= df["category"] == cat
    days = df["txn_at"].dt.date
    mask &= (days >= start) & (days < end)

    merchant = q.get("merchant")
    if merchant:
        mask &= df["merchant"].fillna("").str.contains(str(merchant), case=False, regex=False)

    rows = df[mask]
    span = f"{start:%d %b %Y} → {end - dt.timedelta(days=1):%d %b %Y}"
    if rows.empty:
        return f"No matching expenses between {span}."

    what = " / ".join(x for x in [cat, merchant] if x) or "all spending"
    out = f"**{what}** ({span}): **{inr(rows['amount'].sum())}** across {len(rows)} transaction(s)"

    by = q.get("group_by")
    if by == "category":
        g = rows.groupby("category")["amount"].sum()
        labels = {k: f"{theme.cat_emoji(k)} {k}" for k in g.index}
    elif by == "merchant":
        g = rows.assign(_m=rows["merchant"].map(pretty_name)).groupby("_m")["amount"].sum()
        labels = {k: k for k in g.index}
    elif by == "day":
        g = rows.groupby(rows["txn_at"].dt.date)["amount"].sum()
        labels = {k: f"{k:%a, %d %b}" for k in g.index}
    else:
        return out
    g = g.sort_values(ascending=False).head(10)
    return out + "\n\n" + "\n".join(f"- {labels[k]}: {inr(v)}" for k, v in g.items())


def answer(prompt: str) -> str:
    intent = gemini_json(prompt, SYSTEM)
    if isinstance(intent, dict) and intent.get("action") == "query":
        try:
            return run_query(intent)
        except Exception as e:  # noqa: BLE001 - a bad query should never crash the page
            return f"Sorry, I couldn't work that out ({e}). Try rephrasing the question."
    if isinstance(intent, dict) and intent.get("action") == "chat":
        return intent.get("reply") or "Ask me about your spending, like “top merchants last week”."
    if not has_key():
        return ("I need a Gemini API key (`GEMINI_API_KEY` in `.streamlit/secrets.toml`) to understand "
                "free-form questions. Meanwhile the Dashboard and Insights pages show the same numbers visually.")
    return "I couldn't reach Gemini or understand that one — try again, or rephrase the question."


history: list = st.session_state.setdefault("chat_history", [])

if not history:
    theme.empty_state("💬", "Ask anything about your money", "Pick a starter or type your own question below.")
    cols = st.columns(2)
    for i, text in enumerate(SUGGESTIONS):
        if cols[i % 2].button(text, key=f"chat_sugg_{i}", width="stretch"):
            st.session_state["chat_pending"] = text
            st.rerun()
else:
    if st.button("Clear chat", icon=":material/delete:", type="tertiary", key="chat_clear"):
        st.session_state["chat_history"] = []
        st.rerun()

for role, text in history:
    with st.chat_message(role):
        st.markdown(text)

prompt = st.chat_input("Ask about your spending...") or st.session_state.pop("chat_pending", None)
if prompt:
    history.append(("user", prompt))
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Crunching your numbers..."):
            reply = answer(prompt)
        st.markdown(reply)
    history.append(("assistant", reply))

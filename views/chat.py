"""Chat - ask about your spending in plain English.

Gemini turns the question into a small structured query (dates / category / merchant / grouping),
then pandas answers it from your own transactions. Needs GEMINI_API_KEY in secrets.

The last HISTORY_LIMIT messages (and the query behind each answer) are sent along with every
question, so follow-ups like "and last month?" or "same for Swiggy" work."""
import datetime as dt
import json

import streamlit as st

from lib import theme
from lib.categorize import normalize_category
from lib.config import EXPENSE_CATEGORIES, inr, month_bounds, now_ist
from lib.gemini import gemini_json, has_key
from lib.insights import pretty_name
from lib.summary import load_all_transactions, spend_mask

HISTORY_LIMIT = 20  # messages the model can "see" (user + assistant, oldest dropped first)
STORED_LIMIT = 100  # messages kept on screen for this session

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
Classify the user's latest message and reply with JSON only:
{{"action":"query","from":"YYYY-MM-DD","to":"YYYY-MM-DD" (exclusive end),
  "category": one of the categories or null, "merchant": string or null,
  "group_by": "category"|"merchant"|"day"|"none"}}
"this month" means the 1st of this month up to the 1st of next month; "last month" the month before.
or, if it's not a spending question: {{"action":"chat","reply":"short helpful answer"}}
Talk like a normal person texting, not a report. Casual, warm, brief - one or two short sentences,
plain words, no headers, no bullet points, no bold/markdown formatting, max one emoji if any.

You are given the recent conversation. Use it to resolve follow-ups such as "and last month?",
"what about dining?", "same for Swiggy", "break it down by day", "why so high?":
- Reuse the category, merchant, dates and group_by from the most recent query, and change ONLY what
  the user changed in the latest message.
- Drop a filter when the user clearly widens the question ("overall", "across everything", "all categories").
- Treat "it", "that", "those" as referring to the previous answer."""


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

    what = " / ".join(x for x in [cat, merchant] if x) or "your spending"
    n = len(rows)
    plural = "transaction" if n == 1 else "transactions"
    out = f"{what}, {span}: {inr(rows['amount'].sum())} across {n} {plural}."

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
    return out + "\n" + "\n".join(f"{labels[k]} - {inr(v)}" for k, v in g.items())


def conversation_context(history: list) -> str:
    """The last HISTORY_LIMIT messages as plain text. Each assistant turn carries the query that
    produced it, which is what lets the model inherit category / merchant / dates on a follow-up."""
    lines = []
    for item in history[-HISTORY_LIMIT:]:
        role, text = item[0], item[1]
        meta = item[2] if len(item) > 2 else None
        if role == "user":
            lines.append(f"User: {text}")
        else:
            used = f" [query used: {json.dumps(meta, ensure_ascii=False)}]" if meta else ""
            short = text if len(text) <= 400 else text[:400] + "…"
            lines.append(f"Assistant:{used} {short}")
    return "\n".join(lines)


def answer(prompt: str, context: str) -> tuple[str, dict | None]:
    """Returns (reply text, the query dict that produced it - or None for non-query replies)."""
    full = (f"Conversation so far (oldest first):\n{context}\n\n" if context else "") + f"Latest user message: {prompt}"
    intent = gemini_json(full, SYSTEM)
    if isinstance(intent, dict) and intent.get("action") == "query":
        try:
            return run_query(intent), intent
        except Exception as e:  # noqa: BLE001 - a bad query should never crash the page
            return f"Sorry, I couldn't work that out ({e}). Try rephrasing the question.", None
    if isinstance(intent, dict) and intent.get("action") == "chat":
        return intent.get("reply") or "Ask me about your spending, like “top merchants last week”.", None
    if not has_key():
        return ("I need a Gemini API key (`GEMINI_API_KEY` in `.streamlit/secrets.toml`) to understand "
                "free-form questions. Meanwhile the Dashboard and Insights pages show the same numbers visually."), None
    return "I couldn't reach Gemini or understand that one — try again, or rephrase the question.", None


history: list = st.session_state.setdefault("chat_history", [])

if not history:
    theme.empty_state("💬", "Ask anything about your money", "Pick a starter or type your own question below.")
    cols = st.columns(2)
    for i, text in enumerate(SUGGESTIONS):
        if cols[i % 2].button(text, key=f"chat_sugg_{i}", width="stretch"):
            st.session_state["chat_pending"] = text
            st.rerun()
else:
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.caption(f"I remember our last {HISTORY_LIMIT} messages, so follow-ups like “and last month?” work.")
    if right.button("Clear chat", icon=":material/delete:", type="tertiary", key="chat_clear", width="stretch"):
        st.session_state["chat_history"] = []
        st.rerun()

for item in history:  # items are (role, text) or (role, text, query)
    with st.chat_message(item[0]):
        st.markdown(item[1])

prompt = st.chat_input("Ask about your spending...") or st.session_state.pop("chat_pending", None)
if prompt:
    context = conversation_context(history)  # built BEFORE adding this message
    history.append(("user", prompt))
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Crunching your numbers..."):
            reply, used_query = answer(prompt, context)
        st.markdown(reply)
    history.append(("assistant", reply, used_query))
    del history[:-STORED_LIMIT]

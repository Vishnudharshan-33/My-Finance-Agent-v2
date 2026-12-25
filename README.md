# 💸 Expense Tracker v2 (upload-based, one app, ₹0)

A standalone rebuild: no MacroDroid, no Telegram, no always-on background process on your phone.
You export your SMS / bank statement every few days and upload it. Everything — upload, review
Q&A, chat, dashboard — lives in one Streamlit app.

**This is a separate project from your v1 (Telegram) tracker.** It uses its own database tables
(`v2_*`) so nothing here touches your existing data, even if you point it at the same Supabase
project.

## Why this version exists
MacroDroid running continuously on your phone is fragile — Android kills background apps,
especially on Xiaomi/Realme/Oppo/Vivo/Samsung, and a killed macro silently drops transactions.
This version removes that dependency entirely: nothing needs to run on your phone between uploads.

## What's new vs v1
- **Upload-based, not real-time.** SMS Backup & Restore (XML) export, or a bank statement
  (CSV/PDF) — no phone automation, no webhook, no background service.
- **In-app review queue** instead of Telegram — same "what was this for?" buttons, same
  merchant-learning (2 confirmations → auto-categorize next time), just inside the app.
- **Reimbursement netting.** Money people pay you back isn't just "Income" — you tag it as a
  Reimbursement against a specific category (e.g. Groceries), and pick which month it actually
  arrived. The dashboard shows **Gross spent / Reimbursed / Net** per category, netted against the
  month the money *landed*, not the month you originally spent it — matching real cash flow.
- **Investment category.** Tracked and totalled, but excluded from every spend chart — it's money
  set aside, not an expense.
- **EMI category.** Loan/EMI repayments are a regular expense category (charts, budgets, badges).
  Imports auto-file them: merchants named EMI/loan or a known lender (Bajaj Finance, Home Credit,
  …), and unnamed debits whose SMS clearly says an EMI was paid. "Convert to EMI" promo texts are
  ignored, and word-boundary matching keeps "Premium" or "Gemini" from being mistaken for EMI.
- **Export the dashboard as one image.** The **Export image** button on the Dashboard downloads the
  selected month as a single clean PNG (KPIs, category donut, merchants, trend, budgets, income),
  drawn server-side with matplotlib so it looks the same everywhere.
- **Chat tab** for plain-English questions, backed by Gemini. It remembers the last 20 messages, so
  follow-ups like "and last month?" or "same for Swiggy" work. Works fine
  without a Gemini key too — it just says so and points you at the Dashboard/Insights pages instead.
- **Fun Zone.** A level/XP system plus 50+ badges across four groups (Habits, Money skills,
  Lifestyle, Quirky) with progress bars on the ones you haven't unlocked yet.

## Tech stack (all free, no card needed)
| Piece | Tech |
|---|---|
| App (upload, review, chat, dashboard) | **Streamlit**, hosted free on **Streamlit Community Cloud** |
| Database | **Supabase Postgres** (separate `v2_*` tables) |
| LLM | **Gemini free tier** (only used for chat questions and as a parsing fallback) |
| SMS source | **SMS Backup & Restore** app (free, Play Store) — export as XML |
| Bank statement source | CSV or PDF, downloaded from your bank's net banking |

---

## Setup (~15 min)

### 1. Database
In Supabase → **SQL Editor** → paste the contents of `sql/001_init_v2.sql` → **Run**.
This creates `v2_transactions`, `v2_merchant_rules`, `v2_budgets`, `v2_uploads` and grants the
`service_role` the privileges it needs (the same grant step your v1 setup needed).

You can reuse your existing v1 Supabase project — the `v2_` prefix keeps everything separate —
or create a brand new free Supabase project if you'd rather keep them fully apart.

### 2. Secrets
```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```
Fill in:
- `SUPABASE_URL` / `SUPABASE_SERVICE_ROLE_KEY` — Supabase → Project Settings → API
- `GEMINI_API_KEY` — https://aistudio.google.com/apikey
- `APP_PASSWORD` — anything; this gates the whole app since the URL is otherwise public

### 3. Run locally to test
```bash
pip install -r requirements.txt --break-system-packages
streamlit run app.py
```
Open the local URL, enter your password, and try the **Manual Entry** page first — it's the
fastest way to confirm the database connection works before uploading real files.

### 4. Deploy for free, always-on access
1. Push this folder to a **private** GitHub repo (the `.gitignore` keeps your real secrets out).
2. Go to share.streamlit.io → **New app** → pick the repo, branch, and set the main file to
   `app.py`.
3. App **Settings → Secrets** → paste the contents of your filled-in `secrets.toml`.
4. Open the deployed URL on your phone → browser menu → **Add to Home screen**.

---

## How you'll actually use it

1. Every few days: export SMS via **SMS Backup & Restore** → **Upload** page → import.
   Occasionally download a bank CSV statement too, for transactions SMS missed.
2. Go to **Review** → tap through category buttons for anything new. For reimbursements, pick the
   category it offsets and the month the money arrived.
3. Check **Dashboard** for your real net spend per category, and **Chat** for quick questions.
4. Set limits once on **Budgets** — the dashboard will flag anything past 80%/100%.

## Notes & gotchas
- **PDF parsing is best-effort.** It handles statements with one clean transaction per line
  (most SBI/HDFC/ICICI exports). If a PDF doesn't parse well, download the **CSV** version from
  net banking instead — it's far more reliable.
- **Duplicate uploads are safe.** Re-uploading the same file, or a file with overlapping
  transactions from a previous export, is detected and skipped — both at the file level and the
  individual-transaction level.
- **Investment** is excluded from spend totals/charts by design — it shows as its own metric.
- **Image export needs matplotlib** (it's in `requirements.txt`). If you added it to an existing
  environment, run `pip install -r requirements.txt` again; without it the dashboard still works and
  just shows a hint instead of the button.
- **Gemini is optional.** Without a key, uploads/review/manual entry/dashboard all still work;
  only the free-form Chat tab needs it.
- Run the test suite any time after changing parsing logic: `python3 tests/test_parsers.py`

## Upgrading an existing database
Run each migration once in Supabase → **SQL Editor**. They are safe to re-run.

| File | Adds | Needed for |
|---|---|---|
| `sql/001_init_v2.sql` | the four `v2_*` tables | everything |
| `sql/002_accounts.sql` | `v2_transactions.account` | the Dashboard's **Paid from** section, account pickers, account badges |

Until 002 is run the app keeps working — the Dashboard just shows a note instead of the account
breakdown. New categories (Rent, Credit Card Bill, EMI) need **no** database change: categories are free text.

After running 002: Dashboard → **Paid from** → *Detect accounts from saved messages* tags your existing
transactions from the SMS text stored with them. New uploads are tagged automatically.

## Project layout
```
sql/001_init_v2.sql     v2_transactions, v2_merchant_rules, v2_budgets, v2_uploads
lib/config.py           categories, IST helpers, currency formatting
lib/db.py               Supabase client
lib/theme.py            dark theme, login gate, sidebar, shared page/HTML building blocks
lib/nav.py              single source of truth for pages -> router + sidebar + Home quick actions
lib/parse_sms.py        regex SMS parser (ported from v1, same tested patterns)
lib/parse_files.py      SMS-Backup-XML / CSV / PDF -> candidate transaction rows
lib/categorize.py       keyword category guesser (incl. EMI detection), merchant-key normalizer
lib/importer.py         import + dedup + merchant-learning + categorization
lib/summary.py          net-spend (gross/reimbursed/net), Investment total, budgets
lib/insights.py         merchant leaderboards, month-over-month, streaks, headline insights
lib/gemini.py           Gemini REST client (chat + parsing fallback)
lib/report.py           dashboard -> single PNG report (matplotlib, server-side)
app.py                  entry point, password gate, router
views/home.py           KPIs, highlights, recent activity, quick actions
views/dashboard.py      monthly breakdown, top merchants, budgets, image export
views/insights.py       monthly leaders, merchants & spending patterns
views/upload.py         file upload & import (SMS XML / CSV / PDF)
views/review.py         in-app "what was this for?" queue, reimbursement tagging
views/manual_entry.py   cash spends, reimbursements, investments, salary
views/budgets.py        set monthly limits
views/chat.py           natural-language Q&A (remembers the last 20 messages)
views/fun.py            level, XP and badges
tests/test_parsers.py   standalone tests (no pytest needed): python3 tests/test_parsers.py
```

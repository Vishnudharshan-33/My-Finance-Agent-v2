import hashlib

import streamlit as st

from lib.config import EXPENSE_CATEGORIES, now_ist
from lib.gemini import gemini_vision_json, has_key
from lib.importer import import_rows
from lib.parse_files import file_hash, parse_csv_statement, parse_pdf_statement, parse_sms_backup_xml
from lib.parse_image import (
    TYPE_EXPENSE, TYPE_INCOME, build_prompt, editor_frame, find_possible_duplicates, image_hash,
    prepare_image, rows_from_editor, rows_from_payload,
)
from lib.db import table
from lib.summary import has_account_column, load_all_transactions
from lib import theme

theme.page_header("📤", "Upload", "Duplicate files and transactions are detected and skipped automatically")

IMAGE_KIND = "Bill / receipt photo"


def image_flow() -> None:
    """Photos of bills, receipts or payment screenshots -> Gemini reads them -> you check a table -> import."""
    flash = st.session_state.pop("_bill_flash", None)
    if flash:
        st.success(flash[0])
        if flash[1]:
            st.balloons()
        st.page_link("views/review.py", label="Review the rest →", icon="✅")

    if not has_key():
        st.warning("Reading bills needs a Gemini API key. Add `GEMINI_API_KEY` to `.streamlit/secrets.toml` "
                   "(free key at aistudio.google.com/apikey), then reload.")
        return

    files = st.file_uploader("Choose one or more photos", type=["jpg", "jpeg", "png", "webp"],
                             accept_multiple_files=True, key="bill_images")
    if not files:
        st.caption("Paper bills, shop receipts, invoices and screenshots of a payment confirmation all work. "
                   "A flat, well-lit, in-focus photo reads best.")
        return

    # the same photo picked twice counts once
    items, seen = [], set()
    for f in files:
        raw = f.getvalue()
        h = image_hash(raw)
        if h not in seen:
            seen.add(h)
            items.append({"name": f.name, "raw": raw, "hash": h})

    scans = st.session_state.setdefault("img_scan", {})  # hash -> {"rows", "skipped"}; keeps edits from re-calling Gemini
    done = {r["file_hash"] for r in table("v2_uploads").select("file_hash")
            .in_("file_hash", [i["hash"] for i in items]).execute().data}
    todo = [i for i in items if i["hash"] not in done and i["hash"] not in scans]

    if todo and st.button(f"Read {len(todo)} photo{'s' if len(todo) != 1 else ''} with AI",
                          type="primary", width="stretch"):
        errors, prompt = [], build_prompt(now_ist().date())
        bar = st.progress(0.0, text="Starting…")
        for n, it in enumerate(todo):
            bar.progress(n / len(todo), text=f"Reading {it['name']} ({n + 1}/{len(todo)})…")
            try:
                jpg, mime = prepare_image(it["raw"])
            except ValueError as e:
                errors.append(f"{it['name']}: {e}")
                continue
            payload, err = gemini_vision_json(jpg, mime, prompt)
            if err:
                errors.append(f"{it['name']}: {err}")
                if "rate limit" in err.lower():
                    break  # the rest would fail the same way; they stay un-read so the button retries them
                continue
            rows, skipped = rows_from_payload(payload, image_hash=it["hash"], filename=it["name"],
                                              today=now_ist().date())
            scans[it["hash"]] = {"rows": rows, "skipped": skipped}
        bar.empty()
        for msg in errors:
            st.error(msg)

    with st.expander(f"{len(items)} photo{'s' if len(items) != 1 else ''}", expanded=len(items) <= 4):
        cols = st.columns(min(len(items), 4))
        for n, it in enumerate(items):
            if it["hash"] in done:
                status = "✅ already imported"
            elif it["hash"] in scans:
                k = len(scans[it["hash"]]["rows"])
                status = f"{k} bill{'s' if k != 1 else ''} read" if k else "no bill found"
            else:
                status = "not read yet"
            with cols[n % len(cols)]:
                st.image(it["raw"], width=170)
                st.caption(f"{it['name']} · {status}")

    ready = [(i["hash"], i["name"], scans[i["hash"]]) for i in items if i["hash"] in scans]
    for _, name, s in ready:
        if not s["rows"]:
            st.info(f"{name}: no bill or payment found in this photo.")
        elif s["skipped"]:
            st.caption(f"{name}: {s['skipped']} entr{'ies' if s['skipped'] != 1 else 'y'} had no readable amount and "
                       "were skipped - add them on the Manual Entry page if needed.")
    all_rows = [r for _, _, s in ready for r in s["rows"]]
    if not all_rows:
        return

    use_acct = has_account_column()
    dupes = find_possible_duplicates(all_rows, load_all_transactions())
    st.markdown("**Check what was read, fix anything that's off, and untick what you don't want.**")
    if any(dupes):
        st.caption("⚠️ Lines marked as already tracked start unticked: the bank SMS or statement for the same "
                   "payment is probably imported, and importing the bill too would count it twice.")
    config = {
        "Import": st.column_config.CheckboxColumn("Import", help="Untick to skip this bill", width="small"),
        "Date": st.column_config.DateColumn("Date", format="DD MMM YYYY", required=True),
        "Merchant": st.column_config.TextColumn("Merchant", max_chars=60),
        "Amount": st.column_config.NumberColumn("Amount (₹)", min_value=0.01, format="%.2f", required=True),
        "Type": st.column_config.SelectboxColumn("Type", options=[TYPE_EXPENSE, TYPE_INCOME], required=True),
        "Category": st.column_config.SelectboxColumn(
            "Category", options=EXPENSE_CATEGORIES,
            help="Expenses only. Money received is tagged on the Review page (reimbursement, salary...)."),
        "Account": st.column_config.TextColumn("Account", help="e.g. HDFC ••1234 or Cash"),
        "Note": st.column_config.TextColumn("Note", max_chars=200),
        "Check": st.column_config.TextColumn("Check", width="medium"),
        "Bill": st.column_config.TextColumn("Bill", width="small"),
    }
    if not use_acct:
        config["Account"] = None  # hidden until sql/002_accounts.sql has been run
    editor_key = "bill_editor_" + hashlib.md5("".join(h for h, _, _ in ready).encode()).hexdigest()[:10]
    edited = st.data_editor(editor_frame(all_rows, dupes), key=editor_key, hide_index=True, num_rows="fixed",
                            width="stretch", disabled=["Check", "Bill"], column_config=config)

    default_acct = ""
    if use_acct:
        default_acct = st.text_input("Account for bills that don't show one (optional)",
                                     placeholder="e.g. Cash or HDFC ••1234")
    rows = rows_from_editor(edited, all_rows, default_acct)
    n = len(rows)
    c1, c2 = st.columns([3, 1])
    if c1.button(f"Import {n} bill{'s' if n != 1 else ''}", type="primary", width="stretch", disabled=n == 0):
        with st.spinner("Importing..."):
            result = import_rows(rows)
            per_image: dict[str, list] = {}
            for r in rows:
                per_image.setdefault(r["image_hash"], []).append(r)
            for h, rs in per_image.items():
                try:
                    table("v2_uploads").insert({"filename": rs[0]["image_name"], "file_hash": h,
                                                "kind": "image", "row_count": len(rs)}).execute()
                except Exception:  # noqa: BLE001 - already recorded; never fail an import over bookkeeping
                    pass
                scans.pop(h, None)
        st.session_state["_bill_flash"] = (
            f"Imported {result['inserted']} new · {result['skipped_duplicates']} duplicate(s) skipped.",
            result["inserted"] > 0)
        st.rerun()
    if c2.button("Start over", width="stretch", help="Forget the results above (you can read the photos again)"):
        for h, _, _ in ready:
            scans.pop(h, None)
        st.rerun()


kind = st.radio("What are you uploading?",
                ["SMS export (XML)", "Bank statement (CSV)", "Bank statement (PDF)", IMAGE_KIND], horizontal=True)

if kind == IMAGE_KIND:
    image_flow()
else:
    ext = {"SMS export (XML)": "xml", "Bank statement (CSV)": "csv", "Bank statement (PDF)": "pdf"}[kind]
    source_kind = {"xml": "sms_xml", "csv": "csv", "pdf": "pdf"}[ext]

    uploaded = st.file_uploader(f"Choose a .{ext} file", type=[ext])

    if uploaded is not None:
        raw = uploaded.getvalue()
        fhash = file_hash(raw)

        already = table("v2_uploads").select("id,imported_at").eq("file_hash", fhash).maybe_single().execute()
        if already and already.data:
            st.warning(f"This exact file was already imported on {already.data['imported_at'][:10]} — skipping.")
        else:
            with st.spinner("Parsing..."):
                if ext == "xml":
                    rows = parse_sms_backup_xml(raw)
                elif ext == "csv":
                    rows = parse_csv_statement(raw)
                else:
                    try:
                        rows = parse_pdf_statement(raw)
                    except Exception as e:  # noqa: BLE001
                        st.error(f"Couldn't read this PDF ({e}). Try exporting a CSV from your bank's net "
                                  "banking instead — it parses far more reliably than PDF layouts.")
                        rows = []

            if not rows:
                st.info("No transaction-like entries were found in this file.")
            else:
                st.success(f"Found {len(rows)} transaction(s) in the file.")
                with theme.card("preview"):
                    st.dataframe(
                        [{"date": r["txn_at"].strftime("%d %b %Y") if r.get("txn_at") else "?",
                          "amount": r["amount"], "direction": r["direction"], "merchant": r.get("merchant") or "—", "account": r.get("account") or "—"}
                         for r in rows],
                        width="stretch", hide_index=True,
                    )
                default_acct = ""
                if has_account_column():
                    detected = sum(1 for r in rows if r.get("account"))
                    default_acct = st.text_input(
                        "Account for this file (optional)", placeholder="e.g. HDFC ••1234",
                        help=f"{detected} of {len(rows)} rows already have an account detected from the file. "
                             "Whatever you type here is applied to the rest (handy for bank CSVs).")
                if st.button("Import these transactions", type="primary", width="stretch"):
                    with st.spinner("Importing..."):
                        if default_acct.strip():
                            for r in rows:
                                if not r.get("account"):
                                    r["account"] = default_acct.strip()
                        result = import_rows(rows)
                        table("v2_uploads").insert({
                            "filename": uploaded.name, "file_hash": fhash,
                            "kind": source_kind, "row_count": len(rows),
                        }).execute()
                    st.success(
                        f"Imported {result['inserted']} new · {result['skipped_duplicates']} duplicate(s) skipped "
                        f"· {result['auto_categorized']} auto-categorized"
                        + (f" · account added to {result['accounts_filled']} existing row(s)"
                           if result.get("accounts_filled") else "") + "."
                    )
                    if result["inserted"] > 0:
                        st.balloons()
                    st.page_link("views/review.py", label="Review the rest →", icon="✅")

with st.expander("How to export a statement / photograph a bill"):
    st.markdown("""
**SMS (Android):** install **SMS Backup & Restore** (free) → Backup → choose **XML** format →
save/share the file to your computer, then upload it here.

**Bank statement:** most banks' net banking has a **Statement / Download** section with a CSV option —
prefer CSV over PDF when your bank offers both; it parses more reliably.

**Bill / receipt photo:** pick *Bill / receipt photo*, upload one or several JPG/PNG/WEBP images and press
*Read with AI*. You always get an editable table to check before anything is saved. If you already imported
the bank SMS or statement for the same payment, the bill is flagged and left unticked so it isn't counted twice.
""")

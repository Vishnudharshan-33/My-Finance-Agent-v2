import streamlit as st

from lib.importer import import_rows
from lib.parse_files import file_hash, parse_csv_statement, parse_pdf_statement, parse_sms_backup_xml
from lib.db import table
from lib import theme

theme.page_header("📤", "Upload", "Duplicate files and transactions are detected and skipped automatically")

kind = st.radio("What are you uploading?", ["SMS export (XML)", "Bank statement (CSV)", "Bank statement (PDF)"],
                 horizontal=True)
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
                      "amount": r["amount"], "direction": r["direction"], "merchant": r.get("merchant") or "—"}
                     for r in rows],
                    width="stretch", hide_index=True,
                )
            if st.button("Import these transactions", type="primary", width="stretch"):
                with st.spinner("Importing..."):
                    result = import_rows(rows)
                    table("v2_uploads").insert({
                        "filename": uploaded.name, "file_hash": fhash,
                        "kind": source_kind, "row_count": len(rows),
                    }).execute()
                st.success(
                    f"Imported {result['inserted']} new · {result['skipped_duplicates']} duplicate(s) skipped "
                    f"· {result['auto_categorized']} auto-categorized."
                )
                if result["inserted"] > 0:
                    st.balloons()
                st.page_link("views/review.py", label="Review the rest →", icon="✅")

with st.expander("How to export a statement"):
    st.markdown("""
**SMS (Android):** install **SMS Backup & Restore** (free) → Backup → choose **XML** format →
save/share the file to your computer, then upload it here.

**Bank statement:** most banks' net banking has a **Statement / Download** section with a CSV option —
prefer CSV over PDF when your bank offers both; it parses more reliably.
""")

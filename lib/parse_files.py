"""Parsers that turn an uploaded file into a list of raw candidate transactions.
Each returns a list of dicts: {raw_text, txn_at (datetime|None), amount, direction, merchant, source}
Final amount/direction/merchant may be None - the review queue (pages/2) fills gaps via Gemini / the user.
"""
from __future__ import annotations
import csv
import datetime as dt
import hashlib
import io
import re
import xml.etree.ElementTree as ET

from lib.accounts import account_from_statement_header, account_from_statement_line
from lib.categorize import clean_narration_merchant
from lib.config import IST
from lib.parse_sms import parse_sms


def file_hash(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def _epoch_ms_to_ist(ms: str | int) -> dt.datetime | None:
    try:
        return dt.datetime.fromtimestamp(int(ms) / 1000, tz=dt.timezone.utc).astimezone(IST)
    except (ValueError, TypeError, OSError):
        return None


def parse_sms_backup_xml(raw_bytes: bytes) -> list[dict]:
    """SMS Backup & Restore app export format: <smses><sms address=".." date=".." body=".." type=".." /></smses>
    type="1" is received (what we want), type="2" is sent by you."""
    out = []
    root = ET.fromstring(raw_bytes)
    for node in root.findall(".//sms"):
        if node.get("type") != "1":
            continue
        body = node.get("body") or ""
        parsed = parse_sms(body, node.get("address"))
        if not parsed:
            continue
        out.append({
            "raw_text": body,
            "sender": node.get("address"),
            "txn_at": _epoch_ms_to_ist(node.get("date", "0")) or dt.datetime.now(IST),
            "amount": parsed.amount,
            "direction": parsed.direction,
            "merchant": parsed.merchant,
            "account": parsed.account,
            "source": "sms_xml",
        })
    return out


# ---- CSV bank statements: flexible column detection ----
_DATE_COL = re.compile(r"^(txn[\s_-]?)?date$|^value date$|^transaction date$", re.I)
_DESC_COL = re.compile(r"^(narration|description|particulars|details|remarks)$", re.I)
_DEBIT_COL = re.compile(r"^(debit|withdrawal)( amount)?$", re.I)
_CREDIT_COL = re.compile(r"^(credit|deposit)( amount)?$", re.I)
_AMOUNT_COL = re.compile(r"^amount$", re.I)
_TYPE_COL = re.compile(r"^(type|dr/cr|dr_cr)$", re.I)

_DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y", "%d-%b-%y",
                 "%d %b %Y", "%d %b %y", "%m/%d/%Y"]
_DATE_TOKEN_RE = re.compile(r"\d{1,2}[/-](?:\d{1,2}|[A-Za-z]{3,9})[/-]\d{2,4}")


def _parse_date(s: str) -> dt.datetime | None:
    s = s.strip()
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def _num(s: str | None) -> float | None:
    if not s:
        return None
    s = re.sub(r"[^\d.\-]", "", s.replace(",", ""))
    try:
        v = float(s)
        return v if v > 0 else None
    except ValueError:
        return None


def parse_csv_statement(raw_bytes: bytes) -> list[dict]:
    """Generic bank-statement CSV. Handles common column layouts: separate Debit/Credit columns,
    or a single Amount + Type(Dr/Cr) column. Unmapped columns are ignored."""
    text = raw_bytes.decode("utf-8-sig", errors="ignore")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    cols = {h: h for h in reader.fieldnames}
    date_col = next((h for h in cols if _DATE_COL.match(h.strip())), None)
    desc_col = next((h for h in cols if _DESC_COL.match(h.strip())), None)
    debit_col = next((h for h in cols if _DEBIT_COL.match(h.strip())), None)
    credit_col = next((h for h in cols if _CREDIT_COL.match(h.strip())), None)
    amount_col = next((h for h in cols if _AMOUNT_COL.match(h.strip())), None)
    type_col = next((h for h in cols if _TYPE_COL.match(h.strip())), None)

    out = []
    for row in reader:
        desc = (row.get(desc_col) or "").strip() if desc_col else ""
        txn_at = _parse_date(row.get(date_col, "")) if date_col else None

        amount, direction = None, None
        if debit_col and _num(row.get(debit_col)):
            amount, direction = _num(row.get(debit_col)), "debit"
        elif credit_col and _num(row.get(credit_col)):
            amount, direction = _num(row.get(credit_col)), "credit"
        elif amount_col and _num(row.get(amount_col)):
            amount = _num(row.get(amount_col))
            t = (row.get(type_col) or "").strip().lower() if type_col else ""
            direction = "credit" if t.startswith("cr") else "debit"

        if not amount:
            continue
        merchant = clean_narration_merchant(desc)
        merchant = merchant[:60] if merchant else None
        out.append({
            "raw_text": desc or str(row),
            "sender": None,
            "txn_at": txn_at or dt.datetime.now(IST),
            "amount": amount,
            "direction": direction or "debit",
            "merchant": merchant,
            "source": "csv",
        })
    return out


# ---- PDF bank statements: best-effort text-line extraction ----
_PDF_LINE_RE = re.compile(
    r"(?P<date>\d{1,2}[/-][A-Za-z]{3}[/-]\d{2,4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\s+"
    r"(?P<desc>.+?)\s+"
    r"(?P<amount>[\d,]+\.\d{2})\s*(?P<dc>DR|CR|Dr|Cr)?\s*$"
)

# ---- UPI app statements (Google Pay / PhonePe / Paytm transaction history PDFs) ----
# These share one layout: "DD Mon, YYYY  Paid to/Received from <merchant>  ₹amount" on one
# line, followed by a time line, a UPI Transaction ID line, and a bank/source line.
_UPI_LINE_RE = re.compile(
    r"^(?P<date>\d{1,2}\s+[A-Za-z]{3,9},?\s+\d{4})\s+"
    r"(?P<verb>Paid to|Received from|Sent to|Refund from)\s+"
    r"(?P<merchant>.+?)\s+"
    r"₹(?P<amount>[\d,]+(?:\.\d{1,2})?)\s*$"
)
_UPI_TIME_RE = re.compile(r"^(\d{1,2}:\d{2}\s*[AP]M)\b")
_UPI_CREDIT_VERBS = {"received from", "refund from"}


def _parse_upi_date(date_str: str, time_str: str | None) -> dt.datetime | None:
    date_str = date_str.replace(",", "")
    time_str = (time_str or "12:00 AM").replace(" ", "")
    for fmt in ("%d %b %Y %I:%M%p", "%d %B %Y %I:%M%p"):
        try:
            return dt.datetime.strptime(f"{date_str} {time_str}", fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def _looks_like_upi_app_statement(text: str) -> bool:
    return "UPI Transaction ID" in text or "UPI TransactionID" in text


def parse_upi_app_pdf_text(text: str) -> list[dict]:
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = _UPI_LINE_RE.match(line.strip())
        if not m:
            continue
        time_m = _UPI_TIME_RE.match(lines[i + 1].strip()) if i + 1 < len(lines) else None
        txn_at = _parse_upi_date(m.group("date"), time_m.group(1) if time_m else None)
        direction = "credit" if m.group("verb").lower() in _UPI_CREDIT_VERBS else "debit"
        # the "Paid by HDFC Bank 1142" line a few rows down says which account was used
        account = None
        for nxt in lines[i + 1: i + 5]:
            if _UPI_LINE_RE.match(nxt.strip()):
                break  # reached the next transaction
            account = account_from_statement_line(nxt)
            if account:
                break
        out.append({
            "raw_text": line.strip(), "sender": None,
            "txn_at": txn_at or dt.datetime.now(IST),
            "amount": float(m.group("amount").replace(",", "")),
            "direction": direction,
            "merchant": m.group("merchant").strip()[:60] or None,
            "account": account,
            "source": "pdf",
        })
    return out


# ---- Tabular bank-statement PDFs (HDFC/IOB/SBI 'account statement' style) ----
# These render as a real bordered table: Date | Narration | Ref No | Value Dt | Withdrawal | Deposit
# | Balance (or Debit | Credit | Balance). Flattened single-line text extraction can't tell a
# transaction's amount from its running balance - both are just plain decimals sitting at the end
# of the line ('...PAID VIA CRED 16,000.00 285.86': which number is the amount?). pdfplumber's
# extract_tables() keeps each number in its own cell, so we read the actual Debit/Credit column
# instead of guessing from position in flattened text.
_COL_DATE_RE = re.compile(r"\bdate\b|value\s*dt", re.I)
_COL_DESC_RE = re.compile(r"narration|particulars|description|details|remarks", re.I)
_COL_DEBIT_RE = re.compile(r"debit|withdrawal", re.I)
_COL_CREDIT_RE = re.compile(r"credit|deposit", re.I)
_COL_BALANCE_RE = re.compile(r"balance", re.I)
_COL_TYPE_RE = re.compile(r"transaction\s*type|dr\s*/\s*cr|dr_cr", re.I)
# Boilerplate rows that must never be mistaken for a transaction or a narration continuation.
_PDF_FOOTER_RE = re.compile(
    r"opening\s*balance|statement\s*summary|effective\s*available\s*balance|"
    r"generated\s*(on|by)|dr\s*count|closing\s*bal\b", re.I,
)


def _tables_for_page(page) -> list[list[list[str | None]]]:
    """Some bank-statement PDFs (e.g. HDFC) rule only the column dividers, not the row dividers, so
    pdfplumber's default lines-based table detection can't tell where one row ends and the next
    begins and merges an entire page's worth of transactions into a single table row (each cell
    becomes all 13-ish values for the page, newline-joined). The giveaway is a cell with far more
    date tokens than any one transaction row would legitimately have (at most 2, for a statement
    that repeats the value date next to the date). When that happens, re-extract using text-based
    row splitting instead, which breaks on each physical line."""
    tables = page.extract_tables() or []
    merged = any(
        len(_DATE_TOKEN_RE.findall(cell or "")) > 2
        for table in tables for row in table for cell in row
    )
    if merged:
        alt = page.extract_tables({"vertical_strategy": "lines", "horizontal_strategy": "text"})
        if alt:
            return alt
    return tables


def _detect_pdf_table_columns(cells: list[str]) -> dict[str, int] | None:
    """Maps column role -> cell index from a header row. Needs at least a date column and one of
    debit/credit to be usable; everything else (ref no, value date, type) is optional."""
    col: dict[str, int] = {}
    for i, c in enumerate(cells):
        cl = c.lower()
        if not cl:
            continue
        if _COL_TYPE_RE.search(cl):
            col.setdefault("type", i)
        elif _COL_DESC_RE.search(cl):
            col.setdefault("desc", i)
        elif _COL_DEBIT_RE.search(cl):
            col.setdefault("debit", i)
        elif _COL_CREDIT_RE.search(cl):
            col.setdefault("credit", i)
        elif _COL_BALANCE_RE.search(cl):
            col.setdefault("balance", i)
        elif _COL_DATE_RE.search(cl):
            col.setdefault("date", i)
    if "date" in col and ("debit" in col or "credit" in col):
        return col
    return None


def _row_date(cells: list[str], col: dict[str, int]) -> dt.datetime | None:
    idx = col.get("date")
    if idx is None or idx >= len(cells):
        return None
    m = _DATE_TOKEN_RE.search(cells[idx])
    return _parse_date(m.group(0)) if m else None


def _extract_pdf_table_rows(tables: list[list[list[str | None]]]) -> list[dict]:
    """tables: pdfplumber `page.extract_tables()` output, one list per page, concatenated. Column
    roles are detected from each table's header row and carried over to later pages whose header
    doesn't repeat (or repeats as plain text pdfplumber didn't line up as a header row)."""
    col: dict[str, int] = {}
    out: list[dict] = []
    for table in tables:
        for raw_row in table:
            cells = [re.sub(r"\s+", " ", (c or "")).strip() for c in raw_row]
            if not any(cells):
                continue
            joined = " ".join(cells).lower()
            if _PDF_FOOTER_RE.search(joined):
                continue  # opening-balance / summary / generated-on boilerplate, never a transaction
            maybe_col = _detect_pdf_table_columns(cells)
            if maybe_col:
                col = maybe_col
                continue
            if not col:
                continue
            debit = _num(cells[col["debit"]]) if "debit" in col and col["debit"] < len(cells) else None
            credit = _num(cells[col["credit"]]) if "credit" in col and col["credit"] < len(cells) else None
            txn_at = _row_date(cells, col)
            if txn_at is None:
                # No date on this physical row: either a wrapped continuation of the previous
                # transaction's narration (no amount either), or stray boilerplate - never both.
                if out and debit is None and credit is None:
                    desc_idx = col.get("desc")
                    extra = cells[desc_idx] if desc_idx is not None and desc_idx < len(cells) else \
                        " ".join(c for c in cells if c)
                    if extra:
                        out[-1]["raw_text"] = (out[-1]["raw_text"] + " " + extra).strip()
                        cleaned = clean_narration_merchant(out[-1]["raw_text"])
                        out[-1]["merchant"] = cleaned[:60] if cleaned else None
                continue
            if debit is None and credit is None:
                continue  # a date-bearing row with nothing in either amount column - not a transaction
            amount, direction = (debit, "debit") if debit is not None else (credit, "credit")
            desc_idx = col.get("desc")
            if desc_idx is not None and desc_idx < len(cells) and cells[desc_idx]:
                desc = cells[desc_idx]
            else:
                skip = set(col.values())
                desc = " ".join(c for i, c in enumerate(cells) if c and i not in skip)
            desc = re.sub(r"\s+", " ", desc).strip()
            cleaned = clean_narration_merchant(desc)
            out.append({
                "raw_text": desc or "Bank transaction", "sender": None,
                "txn_at": txn_at, "amount": amount, "direction": direction,
                "merchant": cleaned[:60] if cleaned else None, "source": "pdf",
            })
    return out


def parse_pdf_statement(raw_bytes: bytes) -> list[dict]:
    """Best-effort PDF parsing. Many bank/UPI-app PDFs don't encode real space characters
    between words, so pdfplumber's default text extraction jams text together
    ("PaidtoSriSaiCoffee"); x_tolerance=1.5 recovers the spacing reliably.
    Tries, in order: the UPI-app layout (GPay/PhonePe/Paytm transaction history), then real table
    extraction for tabular bank-statement PDFs (reads the actual Debit/Credit columns so the
    transaction amount is never confused with the running balance), then falls back to a generic
    one-line-per-transaction layout for anything else."""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
        full_text = "\n".join(p.extract_text(x_tolerance=1.5) or "" for p in pdf.pages)
        tables = [t for page in pdf.pages for t in _tables_for_page(page)]

    if _looks_like_upi_app_statement(full_text):
        rows = parse_upi_app_pdf_text(full_text)
        if rows:
            return rows

    table_rows = _extract_pdf_table_rows(tables)
    if table_rows:
        account = account_from_statement_header(full_text)
        if account:
            for row in table_rows:
                row["account"] = account
        return table_rows

    out = []
    for line in full_text.splitlines():
        m = _PDF_LINE_RE.search(line.strip())
        if not m:
            continue
        amount = _num(m.group("amount"))
        if not amount:
            continue
        dc = (m.group("dc") or "").upper()
        direction = "credit" if dc == "CR" else "debit"
        txn_at = _parse_date(m.group("date").replace("-", "/")) or dt.datetime.now(IST)
        merchant = re.sub(r"\s+", " ", m.group("desc")).strip()[:60] or None
        out.append({
            "raw_text": line.strip(), "sender": None, "txn_at": txn_at,
            "amount": amount, "direction": direction, "merchant": merchant, "source": "pdf",
        })
    return out


def dedup_hash_for(row: dict) -> str:
    basis = f"{row.get('amount')}|{row.get('direction')}|{row.get('merchant')}|{row.get('txn_at')}|{row.get('raw_text','')[:120]}"
    return hashlib.sha256(basis.encode()).hexdigest()

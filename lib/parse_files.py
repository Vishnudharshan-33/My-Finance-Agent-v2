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
        parsed = parse_sms(body)
        if not parsed:
            continue
        out.append({
            "raw_text": body,
            "sender": node.get("address"),
            "txn_at": _epoch_ms_to_ist(node.get("date", "0")) or dt.datetime.now(IST),
            "amount": parsed.amount,
            "direction": parsed.direction,
            "merchant": parsed.merchant,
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

_DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y", "%m/%d/%Y"]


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
        merchant = re.sub(r"\s+", " ", desc)[:60] or None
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
        out.append({
            "raw_text": line.strip(), "sender": None,
            "txn_at": txn_at or dt.datetime.now(IST),
            "amount": float(m.group("amount").replace(",", "")),
            "direction": direction,
            "merchant": m.group("merchant").strip()[:60] or None,
            "source": "pdf",
        })
    return out


def parse_pdf_statement(raw_bytes: bytes) -> list[dict]:
    """Best-effort PDF parsing. Many bank/UPI-app PDFs don't encode real space characters
    between words, so pdfplumber's default extraction jams text together
    ("PaidtoSriSaiCoffee"); x_tolerance=1.5 recovers the spacing reliably.
    Tries the UPI-app layout (GPay/PhonePe/Paytm transaction history) first, then falls
    back to a generic one-line-per-transaction bank statement layout."""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
        full_text = "\n".join(p.extract_text(x_tolerance=1.5) or "" for p in pdf.pages)

    if _looks_like_upi_app_statement(full_text):
        rows = parse_upi_app_pdf_text(full_text)
        if rows:
            return rows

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

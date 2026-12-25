"""Which account or card paid for a transaction, read out of SMS / statement text.

Pure functions (no Streamlit, no database) so they are easy to test. Labels look like
"HDFC ••1234" (bank account), "HDFC Card ••5678" (credit card), "HDFC Debit ••9999" or "Cash"."""
from __future__ import annotations

import re

CASH = "Cash"
UNASSIGNED = "Not tagged"
DOT = "••"

# display name -> (words in an SMS *sender id* such as "VM-HDFCBK", words used in message *text*)
BANKS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "HDFC": (("hdfc",), ("hdfc",)),
    "SBI": (("sbi",), ("sbi", "state bank")),
    "ICICI": (("icici",), ("icici",)),
    "Axis": (("axis",), ("axis",)),
    "Kotak": (("kotak",), ("kotak",)),
    "IDFC First": (("idfc",), ("idfc",)),
    "Yes Bank": (("yesb",), ("yes bank",)),
    "IndusInd": (("indus",), ("indusind",)),
    "PNB": (("pnb",), ("pnb", "punjab national")),
    "Bank of Baroda": (("bob", "baroda"), ("bank of baroda", "bobcard", "bob card")),
    "Canara": (("canara", "canbnk"), ("canara",)),
    "Union Bank": (("unionb",), ("union bank",)),
    "Federal": (("federal", "fedbnk"), ("federal",)),
    "RBL": (("rbl",), ("rbl",)),
    "IDBI": (("idbi",), ("idbi",)),
    "AU Bank": (("aubank",), ("au bank", "au small finance")),
    "HSBC": (("hsbc",), ("hsbc",)),
    "Amex": (("amex",), ("amex", "american express")),
    "OneCard": (("onecard",), ("onecard", "one card")),
    "IOB": (("ioba", "iob"), ("indian overseas bank", "iob", "ioba")),
}

_SENDER_PREFIX = re.compile(r"^[a-z]{2}-", re.I)


def bank_from_sender(sender: str | None) -> str | None:
    """'VM-HDFCBK' -> 'HDFC'. The sender id is the most reliable hint: it is the bank that texted you."""
    if not sender:
        return None
    s = _SENDER_PREFIX.sub("", sender.strip().lower())
    for name, (sender_keys, _) in BANKS.items():
        if any(k in s for k in sender_keys):
            return name
    return None


# In message text a bank name only counts when it reads like *your* bank: followed by bank/card/a-c
# wording or sitting at the very end as a sign-off ("-SBI"), and NOT right after "to"/"at"/"towards".
# That keeps "debited ... to SBI MUTUAL FUND" or "... to HDFC Bank Credit Card" from being mistaken
# for the account the money came out of.
# Boundary note: plain \b fails on bank codes like "HDFC0000776" or "IOBA0001931" (IFSC/sender
# codes), since a following digit is still a "word" character to \b. Use a letter-only boundary
# instead so "HDFC" in "HDFC0000776" still counts as a match.
_TEXT_BANK = [
    (re.compile(rf"(?<!\bto )(?<!\bat )(?<!\btowards )(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])"
                r"(?=\s*(?:bank|credit\s*card|debit\s*card|card|a/?c|acct|account|cc)\b|[\d\W]*$)", re.I), name)
    for name, (_, words) in BANKS.items() for w in words
]
# In a statement line like "Paid by HDFC Bank 1142" the whole line is the account, so any mention counts.
_LOOSE_BANK = [(re.compile(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", re.I), name)
               for name, (_, words) in BANKS.items() for w in words]


def _first_bank(patterns, text: str) -> str | None:
    best = None
    for pat, name in patterns:
        m = pat.search(text)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    return best[1] if best else None


# Words that may sit between "A/c" / "Card" and the digits: "no.", "number", "ending with", masks (XX, **, •)
_GAP = r"[\s:.\-#]*(?:no\.?|number)?[\s:.\-#]*(?:ending(?:\s+(?:with|in))?)?[\s:.\-#]*[xX*•\-.]*\s*"
_DIGITS = r"(\d{4,16})\b(?!\.\d)"
_ACCT_NO = re.compile(r"\b(?:a/?c|acct?|account)\b" + _GAP + _DIGITS, re.I)
_CARD_NO = re.compile(r"\bcard\b" + _GAP + _DIGITS, re.I)
_MASKED = re.compile(r"[xX*•]{2,}\s*(\d{4})\b")
_ENDING = re.compile(r"\bending\s+(?:with\s+|in\s+)?(\d{4})\b", re.I)
_CREDIT = re.compile(r"credit\s*card|\bcredit\s*crd\b|\bcc\b", re.I)
_DEBIT = re.compile(r"debit\s*card", re.I)


def _label(bank: str | None, last4: str | None, kind: str | None) -> str | None:
    tail = f" {DOT}{last4}" if last4 else ""
    if kind == "credit":
        base = f"{bank} Card" if bank else "Credit Card"
    elif kind == "debit":
        base = f"{bank} Debit" if bank else "Debit Card"
    else:
        base = bank or ("A/c" if last4 else None)
    return f"{base}{tail}" if base else None


def extract_account(text: str | None, sender: str | None = None) -> str | None:
    """Best-effort account/card label for one SMS, or None when nothing identifies it.

    * A bank account number wins over a card number: "debited from A/c XX1234 towards HDFC Credit
      Card XX5678 bill" left the savings account, so that is the account that paid.
    * The bank comes from the SMS sender id first, then from the message text."""
    if not text:
        return None
    bank = bank_from_sender(sender) or _first_bank(_TEXT_BANK, text)
    last4, kind = None, None

    m = _ACCT_NO.search(text)
    if m:
        last4 = m.group(1)[-4:]
    else:
        m = _CARD_NO.search(text)
        if m:
            last4 = m.group(1)[-4:]
            kind = "debit" if (_DEBIT.search(text) and not _CREDIT.search(text)) else "credit"
        else:
            m = _MASKED.search(text) or _ENDING.search(text)
            if m:
                last4 = m.group(1)
            if _CREDIT.search(text):
                kind = "credit"
    return _label(bank, last4, kind)


# ---- UPI-app statement PDFs (GPay / PhonePe / Paytm): the line under each transaction names the account
_STMT = re.compile(r"^(?:paid by|paid to|paid from|debited from|credited to|received in)\s+(.+?)\s*$", re.I)
_TAIL4 = re.compile(r"[xX*•]*\s*(\d{4})$")


def account_from_statement_line(line: str | None) -> str | None:
    """'Paid by HDFC Bank 1142' -> 'HDFC ••1142'. Returns None for any line that is not an account line."""
    m = _STMT.match((line or "").strip())
    if not m:
        return None
    rest = m.group(1)
    if "₹" in rest:  # a payment line, not an account line
        return None
    d = _TAIL4.search(rest)
    last4 = d.group(1) if d else None
    name = rest[: d.start()].strip(" -:•*") if d else rest
    bank = _first_bank(_LOOSE_BANK, rest)
    kind = "credit" if _CREDIT.search(rest) else ("debit" if _DEBIT.search(rest) else None)
    if bank:
        return _label(bank, last4, kind)
    if last4 and name and re.search(r"\bbank\b", name, re.I):
        return f"{name.title()} {DOT}{last4}"
    return None


# ---- Bank-statement PDF headers (HDFC/IOB/SBI 'account statement' style): the customer-details
# block near the top names the bank and the account number once for the whole document.
_HEADER_ACCT_NO = re.compile(r"account\s*no\.?\s*[:\-]?\s*(\d{4,20})\b", re.I)


def account_from_statement_header(text: str | None) -> str | None:
    """Best-effort account label from a whole bank-statement PDF's text (not a single SMS line):
    finds the account number from an 'Account No : ...' line and the bank name from nearby text
    (e.g. the 'HDFC BANK LIMITED' / 'IFSC: HDFC0000776' lines that sit right next to it), e.g.
    'HDFC ••1142'. A whole-document bank search is too easy to fool: the transaction narrations
    themselves are full of *other* banks' names and IFSC prefixes (a UPI handle like '...@SBI-
    SBIN0016209' reads as a standalone 'SBI' mention). Returns None when nothing is found."""
    if not text:
        return None
    m = _HEADER_ACCT_NO.search(text)
    last4 = m.group(1)[-4:] if m else None
    window = text[max(0, m.start() - 600): m.end() + 600] if m else text
    bank = _first_bank(_LOOSE_BANK, window) or _first_bank(_LOOSE_BANK, text)
    return _label(bank, last4, None) if (bank or last4) else None


def account_icon(name: str | None) -> str:
    n = (name or "").lower()
    if name == CASH:
        return "💵"
    if name == UNASSIGNED or not n:
        return "❔"
    if "card" in n or "debit" in n:
        return "💳"
    return "🏦"

"""Regex-based bank/UPI SMS transaction parser (ported & extended from v1, same tested patterns)."""
from __future__ import annotations
import re
from dataclasses import dataclass

from lib.accounts import extract_account

OTP_RE = re.compile(r"\b(otp|one[- ]time|verification code|cvv)\b", re.I)
NOISE_RE = re.compile(r"\b(due|overdue|reminder|offer|pre-?approved|apply now|collect request|requested|click)\b", re.I)
DEBIT_RE = re.compile(r"\b(debited|debit|spent|paid|sent|withdrawn|purchase|purchased|deducted)\b", re.I)
CREDIT_RE = re.compile(r"\b(credited|received|deposited|refund(?:ed)?)\b", re.I)

AMOUNT_PATTERNS = [
    re.compile(r"(?:\b(?:rs\.?|inr)|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.I),
    re.compile(r"\b(?:debited|credited)\s+(?:by|with|for)\s+([\d,]+(?:\.\d{1,2})?)", re.I),
]

NAME = r"[A-Za-z0-9][A-Za-z0-9 &'_-]{1,40}?"
STOP = r"(?=\s+(?:on|via|using|ref\w*|upi|txn|dated|towards|from|avl|bal\w*|a\/c|ac|if|not)\b|[.,;(]|\s*$)"
VPA = r"[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}"

DEBIT_MERCHANT = [
    re.compile(rf"\bat\s+({NAME}){STOP}", re.I),
    re.compile(rf"\b(?:to|towards|vpa)\s+({VPA})", re.I),
    re.compile(r"UPI/(?:P2[MAP]/)?\d*/?([A-Za-z][A-Za-z0-9&'_-]{1,40})", re.I),
    re.compile(rf";\s*({NAME})\s+credited", re.I),
    re.compile(rf"\b(?:trf to|to|towards)\s+({NAME}){STOP}", re.I),
    re.compile(rf"({VPA})", re.I),
]
CREDIT_MERCHANT = [
    re.compile(rf"\b(?:from|by)\s+(?:vpa\s+)?({VPA})", re.I),
    re.compile(rf"\bfrom\s+({NAME}){STOP}", re.I),
]
BAD_MERCHANT = re.compile(r"^(your|you|a/?c|acct|account|bank|upi|ac)\b", re.I)


@dataclass
class ParsedTxn:
    amount: float
    direction: str  # "debit" | "credit"
    merchant: str | None
    account: str | None = None  # e.g. "HDFC ••1234" / "ICICI Card ••4321" - which account/card paid


def _clean_merchant(raw: str) -> str | None:
    m = re.sub(r"\s+", " ", raw.strip())
    if "@" in m:
        m = m.split("@")[0]
    m = re.sub(r"[-_.\s]+$", "", m).strip()
    if len(m) < 2 or BAD_MERCHANT.match(m):
        return None
    return m


def parse_sms(sms: str, sender: str | None = None) -> ParsedTxn | None:
    """Pure regex parse. Returns None if this doesn't look like a real transaction.
    `sender` is the SMS sender id (e.g. 'VM-HDFCBK'); it's the best hint for which bank this is."""
    if OTP_RE.search(sms) or NOISE_RE.search(sms):
        return None

    amount = None
    for pat in AMOUNT_PATTERNS:
        m = pat.search(sms)
        if m:
            amount = float(m.group(1).replace(",", ""))
            break
    if not amount or amount <= 0:
        return None

    if DEBIT_RE.search(sms):
        direction = "debit"
    elif CREDIT_RE.search(sms):
        direction = "credit"
    else:
        return None

    merchant = None
    for pat in (DEBIT_MERCHANT if direction == "debit" else CREDIT_MERCHANT):
        m = pat.search(sms)
        if m:
            merchant = _clean_merchant(m.group(1))
            if merchant:
                break
    return ParsedTxn(amount=amount, direction=direction, merchant=merchant,
                     account=extract_account(sms, sender))

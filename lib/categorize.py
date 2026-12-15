"""Keyword-based category guesser (cheap, local, no API call) and merchant-key normalizer."""
from __future__ import annotations
import re

from lib.config import EXPENSE_CATEGORIES

KEYWORDS = {
    "Dining": ["swiggy", "zomato", "dominos", "mcdonald", "kfc", "starbucks", "cafe",
               "restaurant", "eatsure", "pizza", "biryani", "hotel"],
    "Groceries": ["bigbasket", "blinkit", "zepto", "instamart", "dmart", "jiomart",
                  "reliance fresh", "more retail", "grocery"],
    "Travel": ["uber", "ola", "rapido", "irctc", "redbus", "makemytrip", "goibibo",
               "indigo", "air india", "metro", "fastag", "petrol", "fuel", "yatra"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "decathlon", "croma"],
    "Bills": ["jio", "airtel", "vodafone", "vi ", "bescom", "kseb", "electricity",
              "tata power", "broadband", "recharge", "gas", "insurance", "lic"],
    "Entertainment": ["netflix", "spotify", "bookmyshow", "hotstar", "prime video",
                       "youtube", "pvr", "inox", "sonyliv"],
    "Health": ["apollo", "pharmacy", "medplus", "1mg", "pharmeasy", "hospital", "clinic", "netmeds"],
    "Investment": ["mutual fund", "zerodha", "groww", "upstox", "sip ", "nps", "fd ", "ppf", "kuvera", "coin"],
}


def guess_category(merchant: str | None) -> str | None:
    if not merchant:
        return None
    m = merchant.lower()
    for cat, words in KEYWORDS.items():
        if any(w in m for w in words):
            return cat
    return None


def normalize_category(c: str | None, allowed: list[str] | None = None) -> str | None:
    if not c:
        return None
    allowed = allowed or EXPENSE_CATEGORIES
    c = c.strip().lower()
    for a in allowed:
        if a.lower() == c:
            return a
    return None


_STOP_WORDS = {"the", "pvt", "ltd", "india", "limited", "inc"}


def merchant_key(merchant: str | None) -> str | None:
    if not merchant:
        return None
    m = merchant.lower()
    if "@" in m:
        m = m.split("@")[0]
    m = re.sub(r"[^a-z0-9 ]+", " ", m).strip()
    words = [w for w in m.split() if w not in _STOP_WORDS][:2]
    return " ".join(words) or None

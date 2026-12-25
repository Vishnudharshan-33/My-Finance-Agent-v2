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


# EMI / loan repayments. Word-boundary regex on purpose: a plain substring check for "emi" would
# wrongly catch "Premium", "Gemini", etc. Lenders are matched by name since their debits often
# carry no "EMI" word at all.
_EMI_RE = re.compile(
    r"\b(emi|emis|loan|loans)\b|bajaj\s*fin|bajaj\s*housing|home\s*credit|tvs\s*credit|hdb\s*fin|"
    r"fullerton|poonawalla|kreditbee|moneyview|moneytap|zestmoney|hero\s*fincorp|muthoot|manappuram|"
    r"cholamandalam|piramal|aditya\s*birla\s*fin|l&t\s*fin|lnt\s*fin"
)
# SMS text only counts when it clearly says an EMI was *paid*, not an offer to convert a purchase.
_EMI_WORD_RE = re.compile(r"\bemis?\b")
_EMI_PROMO_RE = re.compile(r"convert|offer|eligible|into\s+emi|to\s+emi|no[\s-]?cost|upgrade|pre-?approved")

# Paying a credit card's bill (CRED, "HDFC Credit Card", "SBI Card"...). Word boundaries again, so
# "Credited" / "Discredit" never trigger it. Checked after EMI so "Home Credit" stays an EMI.
_CC_BILL_RE = re.compile(
    r"credit\s*card|\bcredit\s*crd\b|\bcc\s*(?:bill|payment|pay|dues?)\b|\bcard\s*(?:bill|payment|dues?|outstanding)\b|"
    r"\bcred\b|sbi\s*card|sbicard|\bonecard\b|\bone\s*card\b|\bamex\b|american\s*express|"
    r"\b(?:hdfc|icici|axis|kotak|idfc|yes|rbl|indusind|au)\s*(?:bank\s*)?(?:cc|credit)\b"
)

# Rent: the word "rent" on its own ("Rent", "House Rent"), a landlord, or a rent app. Not "Current",
# "Parent" (word boundary), and not "Rent a car" / "Rent the Runway" (those aren't your home rent).
_RENT_RE = re.compile(
    r"\brent\b(?!\s+(?:a|an|the)\b)|\blandlord\b|\bhouse\s*owner\b|\bnobroker\b|\bnestaway\b|\brentomojo\b"
)

# Home: household maintenance, repairs and furnishing - distinct from Rent (what you pay to live
# somewhere) and from Groceries/Shopping (day-to-day buys). Checked after Rent so "House Rent"
# stays Rent, not Home.
_HOME_RE = re.compile(
    r"\bfurniture\b|\burban\s*ladder\b|\bpepperfry\b|\bhome\s*(?:centre|center|depot)\b|"
    r"\bhardware\b|\bplumber\b|\belectrician\b|\bcarpenter\b|\bpainter\b|\bmaid\b|\bhousekeep(?:ing|er)\b|"
    r"\bikea\b|\bhome\s*appliance\b|\bpest\s*control\b|\bhome\s*repair\b|\bhousehold\b"
)


def looks_like_emi(text: str | None) -> bool:
    """True when raw SMS/statement text reads like an EMI debit (and not an 'convert to EMI' promo)."""
    if not text:
        return False
    t = text.lower()
    return bool(_EMI_WORD_RE.search(t)) and not _EMI_PROMO_RE.search(t)


def guess_category(merchant: str | None) -> str | None:
    if not merchant:
        return None
    m = merchant.lower()
    if _EMI_RE.search(m):  # checked first: "LIC Housing Loan" is an EMI, not an insurance bill
        return "EMI"
    if _CC_BILL_RE.search(m):
        return "Credit Card Bill"
    if _RENT_RE.search(m):
        return "Rent"
    if _HOME_RE.search(m):
        return "Home"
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


# Raw bank-statement narration text, not an SMS - CSV/PDF statements have no merchant extraction
# like parse_sms.py does, so "UPI/670112494987/DR/MOHAMMED SHAFI/FDR/note" or
# "UPI-KANNAN P-****1728@AXL-IOBA0001931-670130497396-PAIDVI" land in the merchant column as-is.
# These two layouts cover the common IOB/SBI/HDFC narration formats; anything else falls back to
# the original text, just whitespace-collapsed.
_UPI_SLASH_RE = re.compile(r"^UPI/\d+/(?:DR|CR)/([^/]+)", re.I)
_UPI_DASH_RE = re.compile(r"^UPI-([A-Za-z][A-Za-z .]*?)-", re.I)


def clean_narration_merchant(desc: str | None) -> str | None:
    """Pulls a readable name out of raw bank-statement narration text.
    'UPI/670112494987/DR/MOHAMMED SHAFI/FDR/jefri wif' -> 'Mohammed Shafi'
    'UPI-KANNAN P-****1728@AXL-IOBA0001931-670130497396-PAIDVI' -> 'Kannan P'
    Falls back to the whitespace-collapsed original text when no pattern matches."""
    if not desc:
        return None
    d = re.sub(r"\s+", " ", desc.strip())
    m = _UPI_SLASH_RE.match(d) or _UPI_DASH_RE.match(d)
    if m:
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        if name:
            return name.title()
    return d or None


def merchant_key(merchant: str | None) -> str | None:
    if not merchant:
        return None
    m = merchant.lower()
    if "@" in m:
        m = m.split("@")[0]
    m = re.sub(r"[^a-z0-9 ]+", " ", m).strip()
    words = [w for w in m.split() if w not in _STOP_WORDS][:2]
    return " ".join(words) or None

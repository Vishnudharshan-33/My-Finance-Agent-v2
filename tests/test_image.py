"""Run: python3 tests/test_image.py   (no pytest needed; no network, no database)

Covers the bill-photo feature: model JSON -> rows, image preparation, duplicate warnings, the editable
preview table, the importer changes (explicit category, note, merchant learning) and the Gemini vision
client's error handling."""
import base64
import datetime as dt
import io
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from PIL import Image  # noqa: E402

from lib import parse_image as pi  # noqa: E402
from lib.config import EXPENSE_CATEGORIES, IST  # noqa: E402

FAILS = []
TODAY = dt.date(2026, 12, 14)


def check(name, got, want):
    ok = got == want
    if not ok:
        FAILS.append(name)
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      got  {got!r}\n      want {want!r}"))


# ---------------------------------------------------------------- amounts
for raw, want in [(450, 450.0), ("₹1,250.50", 1250.5), ("Rs. 450", 450.0), ("INR 1,200.00", 1200.0),
                  ("450.", 450.0), ("  ₹ 99 ", 99.0), (np.float64(12.5), 12.5), (np.int64(7), 7.0),
                  (0, None), (-5, None), ("abc", None), ("free", None), (True, None), (None, None),
                  (1e12, None), (float("nan"), None), (float("inf"), None), ([], None), (pd.NA, None)]:
    check(f"amount {raw!r}", pi._to_amount(raw), want)

# ---------------------------------------------------------------- dates / times / accounts
for raw, want in [("2026-11-05", dt.date(2026, 11, 5)), ("05/11/2026", dt.date(2026, 11, 5)),
                  ("5 Nov 2026", dt.date(2026, 11, 5)), ("05 November 2026", dt.date(2026, 11, 5)),
                  ("2026-11-05T10:30:00", dt.date(2026, 11, 5)), ("05-11-26", dt.date(2026, 11, 5)),
                  ("2026-12-15", dt.date(2026, 12, 15)),     # tomorrow is tolerated (timezone slack)
                  ("2027-06-01", None), ("2026-13-45", None), ("garbage", None), (None, None), (20261105, None)]:
    check(f"date {raw!r}", pi._parse_date(raw, TODAY), want)
check("time 10:05", pi._parse_time("10:05"), dt.time(10, 5))
check("time 23:59:10", pi._parse_time("23:59:10"), dt.time(23, 59))
check("time 24:00 rejected", pi._parse_time("24:00"), None)
check("time 9:5 rejected", pi._parse_time("9:5"), None)
check("time none", pi._parse_time(None), None)

for raw, want in [("HDFC Bank 1142", "HDFC ••1142"), ("Indian Overseas Bank 4570", "Indian Overseas Bank ••4570"),
                  ("Cash", "Cash"), ("cash", "Cash"), ("Google Pay", None), ("UPI", None), ("", None), (None, None)]:
    check(f"account {raw!r}", pi._account(raw), want)

# ---------------------------------------------------------------- model JSON -> rows
H = "a1b2c3d4e5f6a7b8"
full = {"transactions": [{
    "merchant": "  Raja   Enterprises ", "amount": "₹1,250.50", "direction": "debit", "date": "2026-11-05",
    "time": "18:42", "account": "HDFC Bank 1142", "category": "groceries", "summary": "Rice, dal,  oil"}]}
rows, skipped = pi.rows_from_payload(full, image_hash=H, filename="bill.jpg", today=TODAY)
r = rows[0]
check("one row, none skipped", (len(rows), skipped), (1, 0))
check("merchant whitespace collapsed", r["merchant"], "Raja Enterprises")
check("amount parsed from string", r["amount"], 1250.5)
check("direction debit", r["direction"], "debit")
check("txn_at uses bill date+time in IST", r["txn_at"], dt.datetime(2026, 11, 5, 18, 42, tzinfo=IST))
check("category normalised", r["category"], "Groceries")
check("account normalised", r["account"], "HDFC ••1142")
check("note = summary", r["note"], "Rice, dal, oil")
check("source is image", r["source"], "image")
check("image hash carried", r["image_hash"], H)
check("raw_text is stable & carries the hash", r["raw_text"], "[bill image a1b2c3d4e5] Raja Enterprises Rice, dal, oil")
check("date not missing", r["date_missing"], False)

rows, _ = pi.rows_from_payload({"transactions": [{"merchant": "Apollo Pharmacy", "amount": 80, "category": "Gadgets"}]},
                               image_hash=H, filename="x.jpg", today=TODAY)
check("bad category falls back to keyword guess", rows[0]["category"], "Health")
check("missing date -> flagged, today, noon", (rows[0]["date_missing"], rows[0]["txn_at"]),
      (True, dt.datetime(2026, 12, 14, 12, 0, tzinfo=IST)))
rows, _ = pi.rows_from_payload({"transactions": [{"merchant": "Zzz Shop 77", "amount": 10, "category": "Gadgets"}]},
                               image_hash=H, filename="x.jpg", today=TODAY)
check("unknown merchant + bad category -> no category", rows[0]["category"], None)

rows, _ = pi.rows_from_payload({"transactions": [{"merchant": "Shop", "amount": 5, "date": "2027-06-01"}]},
                               image_hash=H, filename="x.jpg", today=TODAY)
check("future date treated as missing", (rows[0]["date_missing"], rows[0]["txn_at"].date()), (True, TODAY))

rows, _ = pi.rows_from_payload({"transactions": [{"merchant": "Refund Co", "amount": 300, "direction": "Credit",
                                                  "category": "Dining"}]}, image_hash=H, filename="x.jpg", today=TODAY)
check("credit keeps no category", (rows[0]["direction"], rows[0]["category"]), ("credit", None))

junk = {"transactions": [{"amount": "free"}, "text", None, {"amount": 0}, {"merchant": "x"}, {"amount": -3}]}
check("junk items are skipped, not fatal", pi.rows_from_payload(junk, image_hash=H, filename="x", today=TODAY), ([], 6))
check("payload as bare list", len(pi.rows_from_payload([{"merchant": "A", "amount": 5}], image_hash=H, filename="x", today=TODAY)[0]), 1)
check("payload as bare dict", len(pi.rows_from_payload({"merchant": "A", "amount": 5}, image_hash=H, filename="x", today=TODAY)[0]), 1)
for bad in (None, "oops", 42, {"transactions": "oops"}, {}, {"transactions": []}):
    check(f"payload {bad!r} -> nothing", pi.rows_from_payload(bad, image_hash=H, filename="x", today=TODAY), ([], 0))
rows, _ = pi.rows_from_payload({"transactions": [{"merchant": "M" * 200, "amount": 5, "summary": "s" * 300}]},
                               image_hash=H, filename="x", today=TODAY)
check("merchant capped at 60, summary at 100", (len(rows[0]["merchant"]), len(rows[0]["note"])), (60, 100))
rows, _ = pi.rows_from_payload({"transactions": [{"merchant": 123, "amount": 5}]}, image_hash=H, filename="x", today=TODAY)
check("non-text merchant ignored", rows[0]["merchant"], None)

# ---------------------------------------------------------------- the prompt
p = pi.build_prompt(TODAY)
check("prompt lists every category", all(c in p for c in EXPENSE_CATEGORIES), True)
check("prompt has date + single-bill rule", ("2026-12-14" in p, "ONE transaction" in p), (True, True))

# ---------------------------------------------------------------- image preparation
buf = io.BytesIO()
Image.new("RGBA", (4000, 3000), (255, 0, 0, 255)).save(buf, "PNG")
jpg, mime = pi.prepare_image(buf.getvalue())
im = Image.open(io.BytesIO(jpg))
check("big image shrunk to 1600 max side, jpeg", (max(im.size), im.format, mime), (1600, "JPEG", "image/jpeg"))
check("aspect ratio kept", im.size, (1600, 1200))

buf = io.BytesIO()
Image.new("RGB", (50, 40), "blue").save(buf, "PNG")
check("small image not upscaled", Image.open(io.BytesIO(pi.prepare_image(buf.getvalue())[0])).size, (50, 40))

buf = io.BytesIO()
Image.new("RGBA", (30, 30), (0, 0, 0, 0)).save(buf, "PNG")  # fully transparent
px = Image.open(io.BytesIO(pi.prepare_image(buf.getvalue())[0])).getpixel((5, 5))
check("transparent PNG flattened to white, not black", all(c > 240 for c in px), True)

buf = io.BytesIO()
exif = Image.Exif()
exif[0x0112] = 6  # "rotate 90° to display" - how phones store a portrait photo
Image.new("RGB", (200, 100), "red").save(buf, "JPEG", exif=exif)
check("EXIF rotation applied (200x100 -> 100x200)", Image.open(io.BytesIO(pi.prepare_image(buf.getvalue())[0])).size, (100, 200))

buf = io.BytesIO()
Image.new("L", (20, 20), 128).save(buf, "PNG")
check("greyscale accepted", Image.open(io.BytesIO(pi.prepare_image(buf.getvalue())[0])).mode, "RGB")
for bad in (b"", b"not an image at all", b"%PDF-1.4 hello"):
    try:
        pi.prepare_image(bad)
        check(f"unreadable {bad[:12]!r} raises ValueError", "no error", "ValueError")
    except ValueError:
        check(f"unreadable {bad[:12]!r} raises ValueError", "ValueError", "ValueError")

# ---------------------------------------------------------------- already tracked?
def ts(s):
    return pd.to_datetime(s, utc=True).tz_convert("Asia/Kolkata")


existing = pd.DataFrame({
    "amount": [450.0, 450.0, 999.0, 80.0],
    "direction": ["debit", "credit", "debit", "debit"],
    "txn_at": [ts("2026-11-05 06:00"), ts("2026-11-05 06:00"), ts("2026-11-05 06:00"), ts("2026-11-01 06:00")],
})


def mk(amount, direction, when):
    return {"amount": amount, "direction": direction, "txn_at": when}


cand = [
    mk(450.0, "debit", dt.datetime(2026, 11, 5, 18, 0, tzinfo=IST)),    # same day -> dup
    mk(450.0, "debit", dt.datetime(2026, 11, 6, 11, 0, tzinfo=IST)),    # < 1 day later -> dup
    mk(450.0, "debit", dt.datetime(2026, 11, 10, 11, 0, tzinfo=IST)),   # 5 days later -> not dup
    mk(450.5, "debit", dt.datetime(2026, 11, 5, 18, 0, tzinfo=IST)),    # different amount -> not dup
    mk(999.0, "credit", dt.datetime(2026, 11, 5, 18, 0, tzinfo=IST)),   # other direction -> not dup
    mk(80.0, "debit", dt.datetime(2026, 11, 1, 20, 0, tzinfo=IST)),     # dup
]
check("duplicate flags", pi.find_possible_duplicates(cand, existing), [True, True, False, False, False, True])
check("empty df -> no dupes", pi.find_possible_duplicates(cand, pd.DataFrame()), [False] * 6)
check("None df -> no dupes", pi.find_possible_duplicates(cand, None), [False] * 6)
check("df missing columns -> no dupes", pi.find_possible_duplicates(cand, pd.DataFrame({"x": [1]})), [False] * 6)

# ---------------------------------------------------------------- preview table <-> rows
payload = {"transactions": [
    {"merchant": "Raja Enterprises", "amount": 450, "date": "2026-11-05", "time": "18:42", "category": "Groceries",
     "account": "HDFC Bank 1142", "summary": "Rice"},
    {"merchant": "Sri Sai Coffee", "amount": 35, "date": "2026-11-05", "category": "Dining"},
    {"merchant": "Refund Co", "amount": 300, "direction": "credit", "date": "2026-11-06"},
]}
orig, _ = pi.rows_from_payload(payload, image_hash=H, filename="bill.jpg", today=TODAY)
frame = pi.editor_frame(orig, [False, True, False])
check("editor columns", list(frame.columns), pi.EDITOR_COLS)
check("duplicates start unticked", list(frame["Import"]), [True, False, True])
check("types shown", list(frame["Type"]), [pi.TYPE_EXPENSE, pi.TYPE_EXPENSE, pi.TYPE_INCOME])
check("credit shows no category", pd.isna(frame["Category"].iloc[2]), True)
check("check column explains duplicate + missing date",
      (frame["Check"].iloc[1], frame["Check"].iloc[0]), ("⚠️ similar payment already tracked", ""))
check("empty input -> empty table", len(pi.editor_frame([], [])), 0)

same = pi.rows_from_editor(frame, orig)
check("unedited table -> ticked rows only", [r["merchant"] for r in same], ["Raja Enterprises", "Refund Co"])
check("time of day preserved, tz IST", same[0]["txn_at"], dt.datetime(2026, 11, 5, 18, 42, tzinfo=IST))
check("credit has no category", same[1]["category"], None)

ed = frame.copy()
ed.loc[0, "Amount"] = 99.5
ed.loc[0, "Category"] = "Shopping"
ed.loc[0, "Date"] = dt.date(2026, 11, 2)
ed.loc[0, "Note"] = "n" * 500
ed.loc[1, "Import"] = True
ed.loc[1, "Merchant"] = None
ed.loc[1, "Account"] = ""
ed.loc[2, "Category"] = "Dining"       # nonsense for a credit -> dropped
ed.loc[2, "Type"] = pi.TYPE_INCOME
out = pi.rows_from_editor(ed, orig, default_account=" Cash ")
check("edits applied", (out[0]["amount"], out[0]["category"], out[0]["txn_at"].date()), (99.5, "Shopping", dt.date(2026, 11, 2)))
check("edited date keeps original time", out[0]["txn_at"].time(), dt.time(18, 42))
check("note capped", len(out[0]["note"]), 200)
check("blank merchant -> None; blank account -> default", (out[1]["merchant"], out[1]["account"]), (None, "Cash"))
check("account typed in table wins over default", out[0]["account"], "HDFC ••1142")
check("credit category stripped", out[2]["category"], None)
check("row carries image hash/name for bookkeeping", (out[0]["image_hash"], out[0]["image_name"]), (H, "bill.jpg"))

ed2 = frame.copy()
ed2["Amount"] = ed2["Amount"].astype(object)
ed2.loc[0, "Amount"] = None
ed2.loc[1, "Import"] = True
ed2.loc[1, "Category"] = "NotACategory"
ed2.loc[2, "Date"] = pd.NaT
res = pi.rows_from_editor(ed2, orig)
check("blank amount skipped", [r["merchant"] for r in res], ["Sri Sai Coffee", "Refund Co"])
check("invalid category -> None", res[0]["category"], None)
check("cleared date falls back to the bill's", res[1]["txn_at"].date(), dt.date(2026, 11, 6))
check("extra rows in table ignored", len(pi.rows_from_editor(pd.concat([frame, frame]), orig)), 2)

# ---------------------------------------------------------------- importer (in-memory fake DB)
import lib.importer as imp  # noqa: E402


class R:
    def __init__(self, data):
        self.data = data


class Q:
    def __init__(self, db, name):
        self.db, self.name, self.f, self.single, self.op, self.payload = db, name, [], False, "select", None

    def select(self, _cols="*"):
        return self

    def eq(self, k, v):
        self.f.append((k, v))
        return self

    def maybe_single(self):
        self.single = True
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def upsert(self, payload):
        self.op, self.payload = "upsert", payload
        return self

    def execute(self):
        rows = self.db[self.name]
        if self.op == "insert":
            rows.append({**self.payload, "id": f"id{len(rows)}"})
            return R([])
        if self.op == "upsert":
            for i, r in enumerate(rows):
                if r["merchant_key"] == self.payload["merchant_key"]:
                    rows[i] = dict(self.payload)
                    break
            else:
                rows.append(dict(self.payload))
            return R([])
        hit = [r for r in rows if all(r.get(k) == v for k, v in self.f)]
        if self.single:
            return R(hit[0]) if hit else None   # supabase-py may return None here - the importer must cope
        return R(hit)


DB = {"v2_transactions": [], "v2_merchant_rules": []}
imp.table = lambda name: Q(DB, name)
imp.has_account_column = lambda: True
imp.invalidate_caches = lambda: None


def image_row(merchant, amount, category, note=None, day=5, account="HDFC ••1142"):
    return {"raw_text": f"[bill image x{day}] {merchant}", "sender": None,
            "txn_at": dt.datetime(2026, 11, day, 12, 0, tzinfo=IST), "amount": amount, "direction": "debit",
            "merchant": merchant, "account": account, "category": category, "note": note, "source": "image"}


res = imp.import_rows([image_row("Raja Enterprises", 450, "Groceries", "Rice, dal")])
t = DB["v2_transactions"][0]
check("explicit category saved as confirmed, not auto", (t["category"], t["status"], t["auto_categorized"]), ("Groceries", "categorized", False))
check("note + account + source saved", (t["note"], t["account"], t["source"]), ("Rice, dal", "HDFC ••1142", "image"))
check("import summary", (res["inserted"], res["auto_categorized"]), (1, 0))
check("merchant learned once", DB["v2_merchant_rules"][0]["hits"], 1)

imp.import_rows([image_row("Raja Enterprises", 300, "Groceries", day=9)])
check("same answer twice -> hits 2", DB["v2_merchant_rules"][0]["hits"], 2)

imp.import_rows([image_row("Raja Enterprises", 120, "Shopping", day=12)])
check("different answer restarts the count", (DB["v2_merchant_rules"][0]["category"], DB["v2_merchant_rules"][0]["hits"]), ("Shopping", 1))

res = imp.import_rows([image_row("Raja Enterprises", 450, "Groceries", "Rice, dal")])
check("same bill again is skipped as a duplicate", (res["inserted"], res["skipped_duplicates"]), (0, 1))

before = len(DB["v2_transactions"])
imp.import_rows([{"raw_text": "Rs 99 debited at SWIGGY", "sender": None, "txn_at": dt.datetime(2026, 11, 6, 9, 0, tzinfo=IST),
                  "amount": 99, "direction": "debit", "merchant": "SWIGGY", "source": "sms_xml"}])
t = DB["v2_transactions"][before]
check("rows without a category still use the keyword guess (unchanged behaviour)", (t["category"], t["auto_categorized"], t["note"]), ("Dining", True, None))

imp.import_rows([{"raw_text": "Refund", "sender": None, "txn_at": dt.datetime(2026, 11, 7, 9, 0, tzinfo=IST),
                  "amount": 300, "direction": "credit", "merchant": "Refund Co", "category": None, "source": "image"}])
t = DB["v2_transactions"][-1]
check("credit without category goes to review", (t["category"], t["status"]), (None, "pending"))
check("credits never create merchant rules", all(r["merchant_key"] != "refund co" for r in DB["v2_merchant_rules"]), True)

# ---------------------------------------------------------------- Gemini vision client
import lib.gemini as g  # noqa: E402


class Resp:
    def __init__(self, status=200, body=None, text=""):
        self.status_code, self._body, self.text = status, body, text

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


calls = []


def fake_post(resp):
    def post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        if isinstance(resp, Exception):
            raise resp
        return resp
    return post


real_post, real_key = g.requests.post, g._key
g._key = lambda: "SECRET-KEY"
IMG = b"\xff\xd8jpegbytes"
ok_body = {"candidates": [{"content": {"parts": [{"text": '{"transactions": [{"amount": 5}]}'}]}}]}
try:
    g.requests.post = fake_post(Resp(200, ok_body))
    data, err = g.gemini_vision_json(IMG, "image/jpeg", "PROMPT")
    check("vision ok -> (data, None)", (data, err), ({"transactions": [{"amount": 5}]}, None))
    c = calls[-1]
    part = c["json"]["contents"][0]["parts"]
    check("image sent as base64 inline_data + prompt", (part[0]["inline_data"], part[1]["text"]),
          ({"mime_type": "image/jpeg", "data": base64.b64encode(IMG).decode()}, "PROMPT"))
    check("API key only in header, never in URL or body", ("SECRET-KEY" in c["url"], "SECRET-KEY" in str(c["json"]), c["headers"]["x-goog-api-key"]),
          (False, False, "SECRET-KEY"))
    check("json mode, temperature 0, 60s timeout", (c["json"]["generationConfig"]["responseMimeType"], c["json"]["generationConfig"]["temperature"], c["timeout"]),
          ("application/json", 0, 60))

    cases = [
        ("429 rate limit", Resp(429), "rate limit"),
        ("403 bad key", Resp(403, text="API key not valid"), "403"),
        ("400 bad request", Resp(400, text="bad"), "400"),
        ("500 server error", Resp(500), "Gemini error 500"),
        ("blocked image", Resp(200, {"candidates": [], "promptFeedback": {"blockReason": "SAFETY"}}), "SAFETY"),
        ("no candidates, no reason", Resp(200, {}), "no answer"),
        ("not JSON text", Resp(200, {"candidates": [{"content": {"parts": [{"text": "sorry, can't"}]}}]}), "couldn't read"),
        ("odd structure", Resp(200, {"candidates": [{"content": {}}]}), "couldn't read"),
        ("body not json", Resp(200, ValueError("bad json")), "couldn't read"),
        ("network down", g.requests.ConnectionError("boom"), "Couldn't reach Gemini"),
        ("timeout", g.requests.Timeout("slow"), "Couldn't reach Gemini"),
    ]
    for name, resp, needle in cases:
        g.requests.post = fake_post(resp)
        data, err = g.gemini_vision_json(IMG, "image/jpeg", "P")
        check(f"vision {name}", (data, isinstance(err, str) and needle.lower() in err.lower()), (None, True))

    g._key = lambda: None
    data, err = g.gemini_vision_json(IMG, "image/jpeg", "P")
    check("vision without a key explains how to get one", (data, "GEMINI_API_KEY" in err), (None, True))
finally:
    g.requests.post, g._key = real_post, real_key

print("\n" + ("ALL PASS" if not FAILS else f"FAILED ({len(FAILS)}): {FAILS}"))
sys.exit(1 if FAILS else 0)

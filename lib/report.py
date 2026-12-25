"""Renders the Dashboard as ONE clean, shareable PNG.

Built server-side with matplotlib (no browser, no screenshot tooling), so the result is identical
on every machine. Everything is drawn on a fixed pixel grid - top to bottom with an explicit y cursor -
so cards can never overlap and the image height simply grows with the content.

Only plain text is used (no emoji): the bundled DejaVu font has the ₹ sign but not colour emoji."""
from __future__ import annotations

import io
import warnings

import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Circle, FancyBboxPatch, Wedge

from lib.config import cat_color, inr, inr_short, month_label, month_short, now_ist

W, PAD, GAP = 1200, 40, 20
COL_W = (W - 2 * PAD - GAP) / 2
DPI = 150  # 1200 units wide -> 1800 px image

BG, CARD, LINE = "#0a0f1e", "#101a30", "#1f2d4d"
TEXT, MUTED, FAINT = "#f4f8ff", "#9fb0cf", "#62729a"
GREEN, BLUE, RED, AMBER = "#34d399", "#60a5fa", "#fb7185", "#fbbf24"


class _Page:
    """Collects drawing operations, then renders them once the final height is known."""

    def __init__(self) -> None:
        self.ops: list = []
        self.y = PAD

    # ---- primitives (all coordinates are pixels at 100 dpi; y grows downward) ----
    def text(self, x, y, s, size=14, color=TEXT, ha="left", weight="normal") -> None:
        s = str(s)
        self.ops.append(lambda ax: ax.text(x, y, s, fontsize=size * 0.72, color=color, ha=ha, va="center",
                                           fontweight=weight, clip_on=False))

    def rect(self, x, y, w, h, fc, ec="none", r=8, alpha=1.0) -> None:
        if w <= 0 or h <= 0:
            return
        r = max(min(r, h / 2, w / 2), 0.1)
        self.ops.append(lambda ax: ax.add_patch(FancyBboxPatch(
            (x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", fc=fc, ec=ec, lw=0.8, alpha=alpha)))

    def bar(self, x, y, w, h, color) -> None:
        if w > 0:
            self.rect(x, y, max(w, h), h, color, r=h / 2)

    def track(self, x, y, w, h) -> None:
        self.rect(x, y, w, h, LINE, r=h / 2, alpha=0.9)

    def dot(self, x, y, r, color) -> None:
        self.ops.append(lambda ax: ax.add_patch(Circle((x, y), r, fc=color, ec="none")))

    def wedge(self, cx, cy, r, t1, t2, width, color) -> None:
        self.ops.append(lambda ax: ax.add_patch(Wedge((cx, cy), r, t1, t2, width=width, fc=color, ec=CARD, lw=1.5)))

    def line(self, xs, ys, color, lw=2.6, marker=False) -> None:
        self.ops.append(lambda ax: ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round",
                                           marker="o" if marker else None, ms=7, mfc=color, mec=BG, mew=1.5))

    def fill(self, xs, ys, color, alpha=0.15) -> None:
        self.ops.append(lambda ax: ax.fill(xs, ys, color=color, alpha=alpha, lw=0))

    def render(self) -> bytes:
        height = self.y + PAD
        fig = Figure(figsize=(W / 100, height / 100), dpi=DPI, facecolor=BG)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, W)
        ax.set_ylim(height, 0)  # y grows downward, like a layout
        ax.axis("off")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # e.g. a merchant name with a glyph the font lacks
            for op in self.ops:
                op(ax)
            buf = io.BytesIO()
            fig.savefig(buf, format="png", dpi=DPI, facecolor=BG)
        return buf.getvalue()


# ------------------------------------------------------------------ helpers
def _df(x) -> pd.DataFrame:
    return x if isinstance(x, pd.DataFrame) else pd.DataFrame()


def _fit(s, size, max_w) -> str:
    """Truncate text to roughly max_w pixels (DejaVu averages ~0.6 em per character)."""
    s = str(s)
    n = max(int(max_w / (size * 0.6)), 4)
    return s if len(s) <= n else s[: n - 1] + "…"


def _card(p: _Page, x, y, w, h, title, sub=None) -> None:
    p.rect(x, y, w, h, CARD, ec=LINE, r=16)
    p.text(x + 24, y + 34, title, 20, TEXT, weight="bold")
    if sub:
        p.text(x + 24, y + 60, sub, 13, MUTED)


def _empty(p: _Page, x, y, w, h, msg) -> None:
    # never higher than 110px into the card, so short cards don't put the message on top of the subtitle
    p.text(x + w / 2, y + max(h / 2, 110), msg, 15, FAINT, ha="center")


def _rank_rows(p: _Page, x, y, w, rows) -> None:
    for i, r in enumerate(rows):
        ry = y + i * 62
        p.text(x, ry + 10, _fit(r["name"], 15, w * 0.62), 15, TEXT, weight="bold")
        p.text(x + w, ry + 10, r["value"], 15, TEXT, ha="right", weight="bold")
        p.track(x, ry + 28, w, 8)
        p.bar(x, ry + 28, w * max(min(r["pct"], 100), 0) / 100, 8, r["color"])
        if r.get("meta"):
            p.text(x, ry + 50, _fit(r["meta"], 12, w), 12, FAINT)


def _budget_color(pct: float) -> str:
    return RED if pct >= 100 else AMBER if pct >= 80 else GREEN


# ------------------------------------------------------------------ the report
def build_dashboard_png(*, month: str, net, prev_total: float, invest: float, merchants, txns, trend,
                        budgets, income) -> bytes:
    """month is 'YYYY-MM'. The frames are exactly what the Dashboard page already computed."""
    net, merchants, txns, trend, budgets, income = (_df(f) for f in (net, merchants, txns, trend, budgets, income))
    p = _Page()

    total_net = float(net["net"].sum()) if not net.empty else 0.0
    total_gross = float(net["gross"].sum()) if not net.empty else 0.0
    total_reimb = float(net["reimbursed"].sum()) if not net.empty else 0.0

    # ---- header
    p.text(PAD, p.y + 14, "EXPENSE TRACKER", 14, GREEN, weight="bold")
    p.text(PAD, p.y + 56, f"{month_label(month)} dashboard", 38, TEXT, weight="bold")
    p.text(W - PAD, p.y + 56, f"Generated {now_ist():%d %b %Y, %H:%M} IST", 14, FAINT, ha="right")
    p.y += 100

    # ---- KPI row
    if prev_total and prev_total > 0:
        pct = (total_net - prev_total) / prev_total * 100
        delta_txt, delta_col = f"{pct:+.0f}% vs last month", (RED if pct > 0 else GREEN)
    else:
        delta_txt, delta_col = "no previous month to compare", FAINT
    kpis = [
        ("NET SPENT", inr(total_net), delta_txt, delta_col),
        ("GROSS SPENT", inr(total_gross), "before reimbursements", MUTED),
        ("REIMBURSED", inr(total_reimb), "paid back to you", MUTED),
        ("INVESTED", inr(invest), "set aside, not spent", MUTED),
    ]
    kw = (W - 2 * PAD - 3 * GAP) / 4
    for i, (label, value, sub, color) in enumerate(kpis):
        x = PAD + i * (kw + GAP)
        p.rect(x, p.y, kw, 120, CARD, ec=LINE, r=16)
        p.text(x + 22, p.y + 30, label, 12, MUTED, weight="bold")
        p.text(x + 22, p.y + 68, value, 30, TEXT, weight="bold")
        p.text(x + 22, p.y + 99, sub, 13, color)
    p.y += 120 + GAP

    # ---- row: donut + gross vs reimbursed
    y0, h = p.y, 470
    lx, rx = PAD, PAD + COL_W + GAP
    _card(p, lx, y0, COL_W, h, "Where it went", "net of reimbursements")
    _card(p, rx, y0, COL_W, h, "Gross vs reimbursed")

    pos = net[net["net"] > 0].sort_values("net", ascending=False) if not net.empty else net
    if pos.empty:
        _empty(p, lx, y0, COL_W, h, "No spend recorded this month")
    else:
        total = float(pos["net"].sum())
        cx, cy, r = lx + 150, y0 + 270, 108
        angle = -90.0
        for _, row in pos.iterrows():
            sweep = float(row["net"]) / total * 360
            p.wedge(cx, cy, r, angle, angle + sweep, 40, cat_color(row["category"]))
            angle += sweep
        p.text(cx, cy - 10, inr_short(total), 26, TEXT, ha="center", weight="bold")
        p.text(cx, cy + 20, "net spent", 13, MUTED, ha="center")
        legend_x = lx + 290
        for i, (_, row) in enumerate(pos.head(9).iterrows()):
            ly = y0 + 108 + i * 36
            p.dot(legend_x, ly, 6, cat_color(row["category"]))
            p.text(legend_x + 16, ly, _fit(row["category"], 14, 120), 14, TEXT)
            p.text(lx + COL_W - 24, ly, f"{inr_short(row['net'])}  ·  {row['net'] / total * 100:.0f}%", 13, MUTED, ha="right")
        if len(pos) > 9:
            p.text(legend_x, y0 + 108 + 9 * 36, f"+{len(pos) - 9} more", 12, FAINT)

    p.dot(rx + COL_W - 214, y0 + 34, 6, BLUE)
    p.text(rx + COL_W - 202, y0 + 34, "Gross", 13, MUTED)
    p.dot(rx + COL_W - 138, y0 + 34, 6, GREEN)
    p.text(rx + COL_W - 126, y0 + 34, "Reimbursed", 13, MUTED)
    gross_rows = net.sort_values("gross", ascending=False).head(8) if not net.empty else net
    if gross_rows.empty:
        _empty(p, rx, y0, COL_W, h, "Nothing to compare yet")
    else:
        gmax = float(gross_rows["gross"].max()) or 1.0
        bx, bl = rx + 150, COL_W - 150 - 24 - 62
        for i, (_, row) in enumerate(gross_rows.iterrows()):
            ry = y0 + 96 + i * 42
            has_reimb = float(row["reimbursed"]) > 0
            p.text(rx + 24, ry + (16 if has_reimb else 10), _fit(row["category"], 14, 118), 14, TEXT)
            gw = bl * float(row["gross"]) / gmax
            p.bar(bx, ry + 4, gw, 12, BLUE)
            p.text(bx + max(gw, 12) + 8, ry + 10, inr_short(row["gross"]), 12, MUTED)
            if has_reimb:
                rw = bl * float(row["reimbursed"]) / gmax
                p.bar(bx, ry + 21, rw, 12, GREEN)
                p.text(bx + max(rw, 12) + 8, ry + 27, inr_short(row["reimbursed"]), 12, MUTED)
    p.y = y0 + h + GAP

    # ---- row: top merchants + biggest transactions
    m_rows, t_rows = [], []
    if not merchants.empty:
        top = float(merchants["amount"].max()) or 1.0
        for _, r in merchants.iterrows():
            visits = int(r["count"])
            m_rows.append({"name": r["merchant"], "value": inr(r["amount"]), "pct": r["amount"] / top * 100,
                           "meta": f"{visits} visit{'s' if visits != 1 else ''}  ·  avg {inr(r['avg'])}", "color": GREEN})
    if not txns.empty:
        top = float(txns["amount"].max()) or 1.0
        for _, r in txns.iterrows():
            t_rows.append({"name": r["merchant"], "value": inr(r["amount"]), "pct": r["amount"] / top * 100,
                           "meta": f"{r['date']}  ·  {r['category']}", "color": cat_color(r["category"])})
    y0 = p.y
    h = 90 + max(len(m_rows), len(t_rows), 1) * 62 + 10
    _card(p, lx, y0, COL_W, h, "Top merchants")
    _card(p, rx, y0, COL_W, h, "Biggest transactions")
    if m_rows:
        _rank_rows(p, lx + 24, y0 + 84, COL_W - 48, m_rows)
    else:
        _empty(p, lx, y0, COL_W, h, "No spend yet this month")
    if t_rows:
        _rank_rows(p, rx + 24, y0 + 84, COL_W - 48, t_rows)
    else:
        _empty(p, rx, y0, COL_W, h, "No spend yet this month")
    p.y = y0 + h + GAP

    # ---- trend (only when there is more than one month to compare)
    if len(trend) > 1:
        y0, h, full = p.y, 300, W - 2 * PAD
        _card(p, PAD, y0, full, h, "Trend", f"net spend, last {len(trend)} active months")
        x0, x1 = PAD + 80, PAD + full - 60
        top_y, base_y = y0 + 120, y0 + h - 64
        vals = [float(v) for v in trend["net"]]
        vmax = max(max(vals), 1.0) * 1.1
        xs = [x0 + (x1 - x0) * i / (len(vals) - 1) for i in range(len(vals))]
        ys = [base_y - (v / vmax) * (base_y - top_y) for v in vals]
        for k in range(4):
            gy = base_y - k * (base_y - top_y) / 3
            p.line([x0 - 20, x1 + 20], [gy, gy], LINE, lw=0.8)
        p.fill([xs[0]] + xs + [xs[-1]], [base_y] + ys + [base_y], GREEN)
        p.line(xs, ys, GREEN, marker=True)
        for x, y, v, m in zip(xs, ys, vals, trend["month"]):
            p.text(x, y - 20, inr_short(v), 13, TEXT, ha="center", weight="bold")
            label = month_short(str(m)) if len(str(m)) == 7 else str(m)
            p.text(x, base_y + 26, label, 13, MUTED, ha="center")
        p.y = y0 + h + GAP

    # ---- row: budgets + income
    inc_rows = []
    if not income.empty:
        top = float(income["amount"].max()) or 1.0
        inc_rows = [{"name": r["category"], "value": inr(r["amount"]), "pct": r["amount"] / top * 100,
                     "color": cat_color(r["category"])} for _, r in income.iterrows()]
    y0 = p.y
    h = 90 + max(len(budgets) * 54, len(inc_rows) * 62, 54) + 10
    _card(p, lx, y0, COL_W, h, "Budgets", month_label(month))
    _card(p, rx, y0, COL_W, h, "Income received", month_label(month))
    if budgets.empty:
        _empty(p, lx, y0, COL_W, h, "No budgets set yet")
    else:
        for i, (_, b) in enumerate(budgets.iterrows()):
            by, w = y0 + 84 + i * 54, COL_W - 48
            pct = float(b["pct"])
            color = _budget_color(pct)
            p.text(lx + 24, by + 10, _fit(b["category"], 15, w * 0.4), 15, TEXT, weight="bold")
            p.text(lx + 24 + w, by + 10, f"{inr_short(b['spent'])} / {inr_short(b['limit'])}  ·  {pct:.0f}%", 13, color, ha="right")
            p.track(lx + 24, by + 28, w, 9)
            p.bar(lx + 24, by + 28, w * min(pct, 100) / 100, 9, color)
    if inc_rows:
        _rank_rows(p, rx + 24, y0 + 84, COL_W - 48, inc_rows)
    else:
        _empty(p, rx, y0, COL_W, h, "No income logged this month")
    p.y = y0 + h + GAP

    p.text(W / 2, p.y + 4, "Generated by Expense Tracker v2", 12, FAINT, ha="center")
    p.y += 20
    return p.render()

"""Excel output with native (editable) Excel charts, via XlsxWriter."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import xlsxwriter
from PIL import Image

from .analysis import combined_clean, fmt_value
from .channels import CHANNELS, METRIC_LABELS, MONEY_METRICS, PERCENT_METRICS

INK, INK2, GRID, PAGE = "#191919", "#666666", "#e7e7e7", "#f9f9f9"
SEV = {"good": ("#006c10", "#e6f4e8", "✔ Strength"), "warning": ("#8a5a00", "#fff4d6", "▲ Watch"),
       "critical": ("#b42324", "#fde8e8", "✖ Problem"), "info": ("#1b64be", "#e8f1fc", "● Note")}


class Fmt:
    def __init__(self, wb, color, currency):
        self.wb, self.color, self.cur = wb, color, currency
        self.cache = {}

    def __call__(self, **kw):
        key = tuple(sorted(kw.items()))
        if key not in self.cache:
            base = {"font_name": "Calibri", "font_size": 10, "font_color": INK, "valign": "vcenter"}
            base.update(kw)
            self.cache[key] = self.wb.add_format(base)
        return self.cache[key]

    def num(self, metric, **kw):
        if metric in PERCENT_METRICS or metric in {"ctr", "open_rate", "bounce_rate", "engagement_rate"}:
            nf = "0.0%"
        elif metric in MONEY_METRICS:
            nf = f'"{self.cur}"#,##0.00'
        elif metric == "position":
            nf = "0.0"
        elif metric == "roas":
            nf = '0.00"x"'
        else:
            nf = "#,##0"
        return self(num_format=nf, **kw)


def sheet_name(name, used):
    n = re.sub(r"[\[\]:*?/\\]", " ", name)[:31].strip() or "Sheet"
    base, i = n, 2
    while n.lower() in used:
        n = f"{base[:28]} {i}"
        i += 1
    used.add(n.lower())
    return n


def _metric_label(c):
    return METRIC_LABELS.get(c, str(c).replace("_", " ").title())


def write_df(ws, F, df: pd.DataFrame, r0, c0, header_color, name=None, table=True):
    """Write a DataFrame as a formatted Excel table. Returns (r_first_data, r_last, cols)."""
    cols = list(df.columns)
    if df.empty:
        ws.write(r0, c0, "No rows", F(italic=True, font_color=INK2))
        return r0 + 1, r0 + 1, cols
    hdr = F(bold=True, font_color="#ffffff", bg_color=header_color, border=1, border_color=header_color, text_wrap=True)
    for j, c in enumerate(cols):
        ws.write(r0, c0 + j, _metric_label(c), hdr)
    for i, row in enumerate(df.itertuples(index=False)):
        for j, v in enumerate(row):
            c = cols[j]
            fmt = F(num_format="yyyy-mm-dd") if c == "date" else (F.num(c) if c in METRIC_LABELS else F(text_wrap=False))
            if v is None or (isinstance(v, float) and pd.isna(v)) or (v is pd.NaT):
                ws.write_blank(r0 + 1 + i, c0 + j, None, fmt)
            elif isinstance(v, pd.Timestamp):
                ws.write_datetime(r0 + 1 + i, c0 + j, v.to_pydatetime(), fmt)
            else:
                ws.write(r0 + 1 + i, c0 + j, v, fmt)
    r_last = r0 + len(df)
    if table:
        ws.autofilter(r0, c0, r_last, c0 + len(cols) - 1)
    return r0 + 1, r_last, cols


def _title(ws, F, title, sub, color, width_cols=12):
    ws.set_row(0, 34)
    ws.set_row(1, 18)
    ws.merge_range(0, 0, 0, width_cols, title, F(bold=True, font_size=18, font_color="#ffffff", bg_color=color, indent=1))
    ws.merge_range(1, 0, 1, width_cols, sub, F(font_color="#ffffff", bg_color=color, indent=1, font_size=10))


def _kpi_tiles(ws, F, kpis, r0, color, per_row=4, span=3):
    for i, k in enumerate(kpis[:16]):
        rr = r0 + (i // per_row) * 4
        cc = (i % per_row) * span
        ws.merge_range(rr, cc, rr, cc + span - 1, k["label"].upper(), F(font_size=8, bold=True, font_color=INK2, bg_color=PAGE, left=2, left_color=color, indent=1))
        ws.merge_range(rr + 1, cc, rr + 1, cc + span - 1, k["value"], F.num(k["metric"], font_size=20, bold=True, bg_color=PAGE, left=2, left_color=color, indent=1, align="left"))
        sub = ""
        if k.get("trend") is not None:
            up = k["trend"] > 0
            good = up != k.get("lower_is_better", False)
            sub = f"{'▲' if up else '▼'} {abs(k['trend']) * 100:.0f}% vs first half"
            subfmt = F(font_size=8, font_color="#006c10" if good else "#b42324", bg_color=PAGE, left=2, left_color=color, indent=1)
        else:
            subfmt = F(font_size=8, font_color=INK2, bg_color=PAGE, left=2, left_color=color, indent=1)
        if k.get("benchmark_display"):
            sub = (sub + "  ·  " if sub else "") + f"benchmark {k['benchmark_display']}"
        ws.merge_range(rr + 2, cc, rr + 2, cc + span - 1, sub, subfmt)
        ws.set_row(rr + 1, 30)
    return r0 + ((min(len(kpis), 16) + per_row - 1) // per_row) * 4


def _style_chart(ch, title, legend=False):
    ch.set_title({"name": title, "name_font": {"size": 11, "bold": True, "color": INK}})
    ch.set_chartarea({"border": {"none": True}, "fill": {"color": "#ffffff"}})
    ch.set_plotarea({"fill": {"color": "#ffffff"}})
    if not legend:
        ch.set_legend({"none": True})
    else:
        ch.set_legend({"position": "bottom", "font": {"color": INK2}})


def _axis(ch, metric=None, cat_date=False):
    nf = "0%" if metric in PERCENT_METRICS or metric in {"ctr", "open_rate", "bounce_rate", "engagement_rate"} else "#,##0"
    ch.set_y_axis({"num_format": nf, "major_gridlines": {"visible": True, "line": {"color": GRID}},
                   "line": {"none": True}, "num_font": {"color": INK2, "size": 9}})
    xa = {"line": {"color": "#c2c2c2"}, "num_font": {"color": INK2, "size": 9}}
    if cat_date:
        xa.update({"date_axis": True, "num_format": "dd mmm"})
    ch.set_x_axis(xa)


def _insights(ws, F, insights, r0, c0=0, width=11):
    ws.merge_range(r0, c0, r0, c0 + width, "Key insights", F(bold=True, font_size=13))
    r = r0 + 1
    for ins in insights:
        fg, bg, tag = SEV.get(ins["severity"], SEV["info"])
        ws.write(r, c0, tag, F(bold=True, font_color=fg, bg_color=bg, font_size=9))
        ws.merge_range(r, c0 + 1, r, c0 + width, ins["text"], F(bg_color=bg, text_wrap=True))
        ws.set_row(r, 30)
        r += 1
    return r + 1


def _insert_image(ws, path, row, col, max_w=360, max_h=260):
    try:
        with Image.open(path) as im:
            w, h = im.size
    except Exception:  # noqa: BLE001
        return 0
    s = min(max_w / w, max_h / h, 1.0)
    ws.insert_image(row, col, path, {"x_scale": s, "y_scale": s, "object_position": 1, "x_offset": 4, "y_offset": 4})
    return int(h * s / 20) + 2   # rows used (≈20px per row)


def _funnel_block(wb, ws, F, r, color, funnel, row0, title="Funnel"):
    ws.merge_range(row0, 0, row0, 5, title, F(bold=True, font_size=13))
    hdr = F(bold=True, font_color="#ffffff", bg_color=color)
    for j, h in enumerate(["Stage", "Volume", "% of top", "Step conversion"]):
        ws.write(row0 + 1, j, h, hdr)
    for i, f in enumerate(funnel):
        rr = row0 + 2 + i
        ws.write(rr, 0, f["label"])
        ws.write(rr, 1, f["value"], F.num("sent"))
        ws.write(rr, 2, f["pct_of_top"], F(num_format="0.0%"))
        ws.write(rr, 3, f["step_rate"] if f["step_rate"] is not None else "", F(num_format="0.0%"))
    ch = wb.add_chart({"type": "bar"})
    sh = ws.get_name()
    ch.add_series({"categories": [sh, row0 + 2, 0, row0 + 1 + len(funnel), 0],
                   "values": [sh, row0 + 2, 1, row0 + 1 + len(funnel), 1],
                   "fill": {"color": color}, "border": {"none": True}, "gap": 40,
                   "data_labels": {"value": True, "num_format": "#,##0", "font": {"color": INK, "size": 9}}})
    ch.set_y_axis({"reverse": True, "line": {"none": True}, "num_font": {"color": INK, "size": 9}})
    ch.set_x_axis({"visible": False, "major_gridlines": {"visible": False}})
    _style_chart(ch, f"{r['label']} funnel")
    ch.set_size({"width": 520, "height": 60 + 48 * len(funnel)})
    ws.insert_chart(row0, 7, ch, {"x_offset": 10})
    return max(row0 + 3 + len(funnel), row0 + int((60 + 48 * len(funnel)) / 20) + 1)


def _ts_df(ts):
    df = pd.DataFrame(ts["series"])
    df.insert(0, "date", pd.to_datetime(ts["dates"]))
    return df


def _trend_charts(wb, ws_charts, F, r, data_sheet, df, r_first, cols, row, col=0, max_charts=6, w=520, h=260):
    """Small multiples: one line chart per metric (never dual-axis)."""
    mets = [c for c in cols if c != "date"]
    order = [m for m in CHANNELS[r["key"]]["funnel"] + ["spend", "revenue", "ctr", "open_rate", "position"] if m in mets]
    order += [m for m in mets if m not in order]
    n = 0
    for m in order[:max_charts]:
        j = cols.index(m)
        ch = wb.add_chart({"type": "line"})
        ch.add_series({"name": _metric_label(m), "categories": [data_sheet, r_first, 0, r_first + len(df) - 1, 0],
                       "values": [data_sheet, r_first, j, r_first + len(df) - 1, j],
                       "line": {"color": r["color"], "width": 2}, "marker": {"type": "none"}, "smooth": False})
        _style_chart(ch, f"{_metric_label(m)} over time")
        _axis(ch, m, cat_date=True)
        if m == "position":
            ch.set_y_axis({"reverse": True, "num_format": "0.0", "major_gridlines": {"visible": True, "line": {"color": GRID}}})
        ch.set_size({"width": w, "height": h})
        ws_charts.insert_chart(row + (n // 2) * 14, col + (n % 2) * 8, ch)
        n += 1
    return row + ((n + 1) // 2) * 14


def write_channel_workbook(path: Path, r: dict, meta: dict):
    wb = xlsxwriter.Workbook(str(path), {"nan_inf_to_errors": True})
    F = Fmt(wb, r["color"], meta.get("currency", "₹"))
    used = set()
    color = r["color"]
    sub = f"{meta.get('client') or 'Marketing report'}  ·  {meta.get('period') or ''}  ·  {len(r['files'])} file(s) analysed"

    # ---------------- Dashboard
    ws = wb.add_worksheet(sheet_name("Dashboard", used))
    ws.hide_gridlines(2)
    ws.set_column(0, 15, 11)
    _title(ws, F, f"{r['label']} performance report", sub, color, 14)
    row = 3
    if r["kpis"]:
        row = _kpi_tiles(ws, F, r["kpis"], row, color) + 1
    else:
        ws.write(row, 0, "No metrics recognised in the uploaded files – see the Notes sheet.", F(italic=True))
        row += 2
    if r["funnel"]:
        row = _funnel_block(wb, ws, F, r, color, r["funnel"], row) + 1
    row = _insights(ws, F, r["insights"], row, 0, 14)

    # ---------------- Trend
    if r["timeseries"]:
        wt = wb.add_worksheet(sheet_name("Trend", used))
        wt.hide_gridlines(2)
        df = _ts_df(r["timeseries"])
        wt.write(0, 0, f"{r['label']} – {r['timeseries']['granularity']}ly trend", F(bold=True, font_size=14))
        r_first, r_last, cols = write_df(wt, F, df, 2, 0, color)
        wt.set_column(0, 0, 12)
        wt.set_column(1, len(cols), 13)
        _trend_charts(wb, ws, F, r, wt.get_name(), df, r_first, cols, row + 1)
        _trend_charts(wb, wt, F, r, wt.get_name(), df, r_first, cols, 2, col=len(cols) + 1, max_charts=12)

    # ---------------- Breakdowns
    for b in r["breakdowns"][:8]:
        wsb = wb.add_worksheet(sheet_name(f"By {b['label']}", used))
        wsb.hide_gridlines(2)
        df = pd.DataFrame(b["rows"], columns=b["columns"])
        wsb.write(0, 0, f"{r['label']} by {b['label'].lower()}  ({b['row_count']} rows, sorted by {_metric_label(b['primary']).lower()})", F(bold=True, font_size=14))
        r_first, r_last, cols = write_df(wsb, F, df, 2, 0, color)
        wsb.set_column(0, 0, 46)
        wsb.set_column(1, len(cols), 13)
        n = min(10, len(df))
        charts_col = len(cols) + 1
        pm = b["primary"]
        if n:
            ch = wb.add_chart({"type": "bar"})
            ch.add_series({"categories": [wsb.get_name(), r_first, 0, r_first + n - 1, 0],
                           "values": [wsb.get_name(), r_first, cols.index(pm), r_first + n - 1, cols.index(pm)],
                           "fill": {"color": color}, "border": {"none": True}, "gap": 60,
                           "data_labels": {"value": True, "num_format": "#,##0", "font": {"size": 8, "color": INK}}})
            _style_chart(ch, f"Top {n} by {_metric_label(pm).lower()}")
            ch.set_y_axis({"reverse": True, "num_font": {"size": 8, "color": INK}, "line": {"color": "#c2c2c2"}})
            ch.set_x_axis({"num_format": "#,##0", "major_gridlines": {"visible": True, "line": {"color": GRID}}, "num_font": {"color": INK2, "size": 8}})
            ch.set_size({"width": 620, "height": 80 + 30 * n})
            wsb.insert_chart(2, charts_col, ch)
            rate = next((c for c in ("conversion_rate", "ctr", "open_rate", "read_rate", "reply_rate", "engagement_rate", "position") if c in cols), None)
            if rate:
                ch2 = wb.add_chart({"type": "bar"})
                ch2.add_series({"categories": [wsb.get_name(), r_first, 0, r_first + n - 1, 0],
                                "values": [wsb.get_name(), r_first, cols.index(rate), r_first + n - 1, cols.index(rate)],
                                "fill": {"color": "#84b9f3" if color == "#257de0" else color, "transparency": 35}, "border": {"none": True}, "gap": 60,
                                "data_labels": {"value": True, "num_format": "0.0%" if rate != "position" else "0.0", "font": {"size": 8, "color": INK}}})
                _style_chart(ch2, f"{_metric_label(rate)} (same top {n})")
                ch2.set_y_axis({"reverse": True, "num_font": {"size": 8, "color": INK}, "line": {"color": "#c2c2c2"}})
                ch2.set_x_axis({"num_format": "0%" if rate != "position" else "0", "major_gridlines": {"visible": True, "line": {"color": GRID}}, "num_font": {"color": INK2, "size": 8}})
                ch2.set_size({"width": 620, "height": 80 + 30 * n})
                wsb.insert_chart(2 + int((80 + 30 * n) / 20) + 2, charts_col, ch2)

    # ---------------- SEO opportunities
    if r["opportunities"]:
        wo = wb.add_worksheet(sheet_name("SEO Opportunities", used))
        wo.hide_gridlines(2)
        wo.write(0, 0, "Striking-distance opportunities (position 4–20, high impressions, below-median CTR)", F(bold=True, font_size=13))
        df = pd.DataFrame(r["opportunities"]).rename(columns={"item": "Query / page"})
        write_df(wo, F, df, 2, 0, color)
        wo.set_column(0, 0, 10)
        wo.set_column(1, 1, 50)
        wo.set_column(2, 6, 13)

    # ---------------- Creatives / screenshots
    if r["images"]:
        wc = wb.add_worksheet(sheet_name("Creatives & Screenshots", used))
        wc.hide_gridlines(2)
        wc.set_column(0, 0, 52)
        wc.set_column(1, 1, 28)
        wc.set_column(2, 2, 70)
        wc.write(0, 0, f"{r['label']} – creatives, ads and screenshots", F(bold=True, font_size=14))
        row_c = 2
        for im in r["images"]:
            wc.write(row_c, 0, im["file"], F(bold=True, font_size=11, font_color=color))
            info = im.get("summary") or "Uploaded screenshot (connect Claude to read metrics and crop individual ads)."
            wc.write(row_c, 2, info, F(text_wrap=True, valign="top"))
            if im.get("feedback"):
                wc.write(row_c + 1, 2, "Creative review: " + im["feedback"], F(text_wrap=True, valign="top", font_color=INK2))
            if im.get("path"):
                used_rows = _insert_image(wc, im["path"], row_c + 1, 0, max_w=380, max_h=300)
                row_c += max(used_rows, 4) + 1
            else:
                row_c += 1
            if im.get("crops"):
                wc.write(row_c, 0, f"{len(im['crops'])} " + ("creatives from this sheet" if im.get("kind") == "embedded"
                                                             else "ads found in this screenshot"), F(bold=True, bg_color=PAGE))
                row_c += 1
                for c in im["crops"]:
                    wc.write(row_c, 1, c["name"] + (f"\n\nStatus: {c['status']}" if c.get("status") else ""),
                             F(bold=True, text_wrap=True, valign="top"))
                    mtxt = "\n".join(f"{_metric_label(k)}: {fmt_value(k, v, F.cur)}" for k, v in c["metrics"].items()) or "No metrics visible"
                    wc.write(row_c, 2, mtxt + ("\n\nReview: " + c["feedback"] if c.get("feedback") else ""), F(text_wrap=True, valign="top"))
                    used_rows = _insert_image(wc, c["path"], row_c, 0, max_w=360, max_h=240)
                    for k in range(max(used_rows, 6)):
                        wc.set_row(row_c + k, 20)
                    row_c += max(used_rows, 6) + 1
            row_c += 1

    # ---------------- Clean data + raw
    clean = combined_clean(r["_tables"])
    if not clean.empty:
        wd = wb.add_worksheet(sheet_name("Clean Data", used))
        wd.write(0, 0, "All recognised rows, normalised to standard metric names", F(bold=True, font_size=12))
        write_df(wd, F, clean.head(20000), 2, 0, color)
        wd.set_column(0, 0, 34)
        wd.set_column(1, len(clean.columns), 14)
        wd.freeze_panes(3, 1)
    for t in r["_tables"][:15]:
        wr = wb.add_worksheet(sheet_name(f"Raw {Path(t.source.split(' › ')[-1]).stem} {t.part}", used))
        wr.write(0, 0, f"Raw data from {t.source} [{t.part}]", F(bold=True))
        mapped = ", ".join(f"{v} → {_metric_label(k)}" for k, v in t.metric_map.items())
        wr.write(1, 0, f"Columns recognised: {mapped}", F(font_color=INK2, font_size=9))
        raw = t.raw.head(20000).copy()
        raw.columns = [str(c) for c in raw.columns]
        hdr = F(bold=True, bg_color=PAGE, border=1, border_color=GRID)
        for j, c in enumerate(raw.columns):
            wr.write(3, j, c, hdr)
        for i, rowv in enumerate(raw.astype(object).where(raw.notna(), None).itertuples(index=False)):
            for j, v in enumerate(rowv):
                if v is not None:
                    wr.write(4 + i, j, v if not isinstance(v, pd.Timestamp) else str(v))
        wr.set_column(0, len(raw.columns), 16)
    if r["notes"]:
        wn = wb.add_worksheet(sheet_name("Notes", used))
        wn.set_column(0, 0, 120)
        wn.write(0, 0, "Processing notes", F(bold=True))
        for i, n in enumerate(r["notes"]):
            wn.write(2 + i, 0, n)
    wb.close()


def write_consolidated_workbook(path: Path, results: dict, overview: dict, rec: dict, meta: dict):
    wb = xlsxwriter.Workbook(str(path), {"nan_inf_to_errors": True})
    F = Fmt(wb, "#1b64be", meta.get("currency", "₹"))
    used = set()
    navy = "#0e3d7e"
    sub = f"{meta.get('client') or ''}  ·  {meta.get('period') or ''}  ·  {overview['channel_count']} channels".strip(" ·")

    # ---------------- Executive summary
    ws = wb.add_worksheet(sheet_name("Executive Summary", used))
    ws.hide_gridlines(2)
    ws.set_column(0, 0, 24)
    ws.set_column(1, 12, 14)
    _title(ws, F, "Consolidated marketing report", sub, navy, 12)
    ws.merge_range(3, 0, 3, 12, rec.get("headline", ""), F(bold=True, font_size=14))
    ws.merge_range(4, 0, 6, 12, rec.get("executive_summary", ""), F(text_wrap=True, valign="top"))
    hdr = ["Channel", "Top of funnel", "Volume", "Response", "Volume ", "Outcome", "Volume  ", "Key rate", "Value", "Spend", "Strengths", "Issues"]
    r0 = 8
    ws.write(r0 - 1, 0, "Channel overview", F(bold=True, font_size=13))
    for j, h in enumerate(hdr):
        ws.write(r0, j, h.strip(), F(bold=True, font_color="#ffffff", bg_color=navy))
    for i, x in enumerate(overview["rows"]):
        rr = r0 + 1 + i
        ws.write(rr, 0, x["label"], F(bold=True, left=4, left_color=x["color"]))
        ws.write(rr, 1, _metric_label(x["reach_metric"]) if x["reach_metric"] else "–")
        ws.write(rr, 2, x["reach"], F.num("sent")) if x["reach"] is not None else ws.write(rr, 2, "–")
        ws.write(rr, 3, _metric_label(x["response_metric"]) if x["response_metric"] else "–")
        ws.write(rr, 4, x["response"], F.num("sent")) if x["response"] is not None else ws.write(rr, 4, "–")
        ws.write(rr, 5, _metric_label(x["outcome_metric"]) if x["outcome_metric"] else "–")
        ws.write(rr, 6, x["outcome"], F.num("sent")) if x["outcome"] is not None else ws.write(rr, 6, "–")
        ws.write(rr, 7, _metric_label(x["key_rate_metric"]) if x["key_rate_metric"] else "–")
        ws.write(rr, 8, x["key_rate"], F(num_format="0.00%")) if x["key_rate"] is not None else ws.write(rr, 8, "–")
        ws.write(rr, 9, x["spend"], F.num("spend")) if x["spend"] else ws.write(rr, 9, "–")
        ws.write(rr, 10, x["good"], F(font_color="#006c10", bold=True))
        ws.write(rr, 11, x["issues"], F(font_color="#b42324", bold=True))
    n = len(overview["rows"])
    sh = ws.get_name()
    chart_row = r0 + n + 3
    for k, (col, title) in enumerate([(4, "Responses by channel (clicks / opens / reads)"), (6, "Outcomes by channel (conversions / leads / replies)")]):
        ch = wb.add_chart({"type": "column"})
        pts = [{"fill": {"color": x["color"]}, "border": {"none": True}} for x in overview["rows"]]
        ch.add_series({"categories": [sh, r0 + 1, 0, r0 + n, 0], "values": [sh, r0 + 1, col, r0 + n, col],
                       "points": pts, "gap": 80, "data_labels": {"value": True, "num_format": "#,##0", "font": {"size": 9, "color": INK}}})
        _style_chart(ch, title)
        _axis(ch)
        ch.set_size({"width": 560, "height": 300})
        ws.insert_chart(chart_row, k * 6, ch)
    if any(x["outcome"] for x in overview["rows"]):
        dn = wb.add_chart({"type": "doughnut"})
        pts = [{"fill": {"color": x["color"]}, "border": {"color": "#ffffff", "width": 2}} for x in overview["rows"]]
        dn.add_series({"categories": [sh, r0 + 1, 0, r0 + n, 0], "values": [sh, r0 + 1, 6, r0 + n, 6], "points": pts,
                       "data_labels": {"percentage": True, "font": {"size": 9, "color": "#ffffff", "bold": True}}})
        dn.set_hole_size(55)
        _style_chart(dn, "Share of outcomes", legend=True)
        dn.set_size({"width": 400, "height": 300})
        ws.insert_chart(chart_row + 16, 0, dn)

    # ---------------- Recommendations
    wr = wb.add_worksheet(sheet_name("Expert Recommendations", used))
    wr.hide_gridlines(2)
    wr.set_column(0, 0, 5)
    wr.set_column(1, 1, 40)
    wr.set_column(2, 2, 14)
    wr.set_column(3, 4, 12)
    wr.set_column(5, 5, 60)
    wr.set_column(6, 6, 60)
    wr.set_column(7, 7, 40)
    _title(wr, F, "5 expert recommendations", "Prioritised by expected impact" + ("  ·  written by Claude from your data" if rec.get("source") == "ai" else "  ·  rule-based analysis"), navy, 7)
    for j, h in enumerate(["#", "Recommendation", "Channel", "Priority", "Effort", "Evidence from your data", "Actions", "Expected impact"]):
        wr.write(3, j, h, F(bold=True, font_color="#ffffff", bg_color=navy))
    pc = {"High": ("#b42324", "#fde8e8"), "Medium": ("#8a5a00", "#fff4d6"), "Low": ("#1b64be", "#e8f1fc")}
    for i, s in enumerate(rec["suggestions"]):
        rr = 4 + i
        wr.set_row(rr, 110)
        top = F(text_wrap=True, valign="top", border=1, border_color=GRID)
        wr.write(rr, 0, i + 1, F(bold=True, font_size=16, valign="top", align="center", font_color=navy, border=1, border_color=GRID))
        wr.write(rr, 1, s["title"], F(bold=True, font_size=11, text_wrap=True, valign="top", border=1, border_color=GRID))
        wr.write(rr, 2, s["channel"], top)
        fg, bg = pc.get(s["priority"], pc["Medium"])
        wr.write(rr, 3, s["priority"], F(bold=True, font_color=fg, bg_color=bg, valign="top", border=1, border_color=GRID))
        wr.write(rr, 4, s["effort"], top)
        wr.write(rr, 5, s["evidence"], top)
        wr.write(rr, 6, "\n".join(f"• {a}" for a in s["actions"]), top)
        wr.write(rr, 7, s["expected_impact"], top)

    # ---------------- Funnels
    wf = wb.add_worksheet(sheet_name("Funnels", used))
    wf.hide_gridlines(2)
    wf.set_column(0, 0, 20)
    wf.set_column(1, 3, 13)
    row = 0
    for r in results.values():
        if r["funnel"]:
            row = _funnel_block(wb, wf, F, r, r["color"], r["funnel"], row, title=r["label"]) + 2

    # ---------------- per-channel summary sheets
    for r in results.values():
        wsc = wb.add_worksheet(sheet_name(r["label"], used))
        wsc.hide_gridlines(2)
        wsc.set_column(0, 15, 11)
        _title(wsc, F, f"{r['label']}", f"{len(r['files'])} file(s): " + ", ".join(r["files"])[:200], r["color"], 14)
        row = _kpi_tiles(wsc, F, r["kpis"], 3, r["color"]) + 1 if r["kpis"] else 4
        if r["timeseries"]:
            df = _ts_df(r["timeseries"])
            # hidden helper data far right for charts
            r_first, _, cols = write_df(wsc, F, df, 2, 30, r["color"], table=False)
            wsc.set_column(30, 30 + len(cols), 11)
            row = _trend_charts(wb, wsc, F, r, wsc.get_name(), df, r_first, cols, row, max_charts=4) + 1
        row = _insights(wsc, F, r["insights"], row, 0, 14)
        if r["breakdowns"]:
            b = r["breakdowns"][0]
            wsc.write(row, 0, f"Top {b['label'].lower()}s", F(bold=True, font_size=13))
            df = pd.DataFrame(b["rows"][:15], columns=b["columns"])
            write_df(wsc, F, df, row + 1, 0, r["color"], table=False)

    # ---------------- all insights
    wi = wb.add_worksheet(sheet_name("All Insights", used))
    wi.set_column(0, 0, 18)
    wi.set_column(1, 1, 12)
    wi.set_column(2, 2, 120)
    for j, h in enumerate(["Channel", "Type", "Insight"]):
        wi.write(0, j, h, F(bold=True, font_color="#ffffff", bg_color=navy))
    rr = 1
    for r in results.values():
        for ins in r["insights"]:
            fg, bg, tag = SEV.get(ins["severity"], SEV["info"])
            wi.write(rr, 0, r["label"])
            wi.write(rr, 1, tag, F(font_color=fg, bg_color=bg, bold=True))
            wi.write(rr, 2, ins["text"])
            rr += 1
    wi.autofilter(0, 0, max(rr - 1, 1), 2)
    wb.close()

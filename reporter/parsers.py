"""Turn messy exports (CSV/TSV/XLSX/XLS/JSON/ZIP/PDF) into clean, canonical tables.

Handles: metadata/comment rows above the header, '#'-prefixed GA4 comment lines,
multiple tables stacked in one CSV, UTF-16 tab-separated LinkedIn exports,
key/value summary sheets, "Total" rows, %, currency, K/M suffixes, durations.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .channels import (AUTO_EVENTS, CROSS_CHANNEL_RE, DATE_SYNONYMS, DIMENSION_SYNONYMS, EXACT_ONLY, METRIC_SYNONYMS,
                       RATE_METRICS)

TABLE_EXT = {".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls", ".json", ".zip", ".pdf"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

_NULLS = {"", "-", "--", "—", "n/a", "na", "none", "null", "nan", "(not set)", "not set", "—%"}
_TOTAL_RE = re.compile(r"^\s*(grand\s+)?totals?\b|^\s*sum\b|^\s*overall\b", re.I)


@dataclass
class Table:
    source: str                 # file name
    part: str                   # sheet / block name
    raw: pd.DataFrame           # as found (with detected header)
    clean: pd.DataFrame         # canonical columns: date?, dimensions..., metrics...
    metric_map: dict = field(default_factory=dict)     # canonical -> original column
    dim_map: dict = field(default_factory=dict)        # dimension key -> original column
    date_col: str | None = None
    kind: str = "breakdown"     # timeseries | breakdown | summary
    group: str = ""             # what the rows partition by (date / campaign / query / summary ...)
    sheet: str = ""             # sheet name (used to route multi-channel workbooks)
    notes: list = field(default_factory=list)

    @property
    def metrics(self):
        return [m for m in self.metric_map]


# ---------------------------------------------------------------- normalising

def norm(s) -> str:
    s = str(s).strip().lower()
    s = s.replace("%", " pct ").replace("&", " and ")
    s = re.sub(r"[\(\)\[\]{}]", " ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


_CURRENCY_WORDS = re.compile(r"\b(inr|usd|eur|gbp|aud|cad|sgd|aed|rs|in|currency|local)\b")


def _strip_currency(n: str) -> str:
    return re.sub(r"\s+", " ", _CURRENCY_WORDS.sub(" ", n)).strip()


def match_metric(col: str) -> str | None:
    n = norm(col)
    is_rate_name = any(w in n.split() for w in ("rate", "pct", "ctr", "percentage", "ratio"))
    n2 = _strip_currency(n.replace(" pct", "").replace("pct ", ""))
    for cand in (n, n2):
        for canon, syns in METRIC_SYNONYMS.items():
            if cand in syns or cand == canon.replace("_", " "):
                return canon
    # containment: longest synonyms first
    pairs = sorted(((s, c) for c, ss in METRIC_SYNONYMS.items() for s in ss), key=lambda x: -len(x[0]))
    for syn, canon in pairs:
        if len(syn) < 3 or syn in EXACT_ONLY:
            continue
        if re.search(rf"\b{re.escape(syn)}\b", n2):
            if is_rate_name and canon not in RATE_METRICS:
                continue
            if not is_rate_name and canon in {"bounce_rate", "engagement_rate", "open_rate", "ctr"}:
                pass
            return canon
    return None


def match_dimension(col: str) -> str | None:
    n = norm(col)
    for key, syns in DIMENSION_SYNONYMS.items():
        if n in syns:
            return key
    best, best_len = None, 0      # the longest synonym found inside the header wins ("page title" beats "title")
    for key, syns in DIMENSION_SYNONYMS.items():
        for s in syns:
            if len(s) > 3 and len(s) > best_len and re.search(rf"\b{re.escape(s)}\b", n):
                best, best_len = key, len(s)
    return best


def is_date_name(col: str) -> bool:
    n = norm(col)
    if n in DATE_SYNONYMS:
        return True
    return bool(re.search(r"\b(date|day|week|month)\b", n)) and not re.search(r"\b(per day|days since|weekday|day of week|hour)\b", n)


# a number with at most a short currency/unit prefix or suffix ("₹3.4K", "INR 1,200", "45 USD", "12x");
# anything longer ("Contact Us (ID 1204686)") is text, not a number
_NUM_RE = re.compile(r"^(?:[^\w\s\-\.(]{1,2}|[A-Za-z]{1,3}\.?)?\s*(-?\d[\d,]*(?:\s\d{3})*\.?\d*|-?\.\d+)\s*"
                     r"([kmb]|lac|lakh|lakhs|cr|crore|crores)?(?:\s*(?:[A-Za-z]{1,5}\.?|[^\w\s]{1,2}))?$", re.I)
_DUR_RE = re.compile(r"^(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*(?:(\d+(?:\.\d+)?)\s*s(?:ec)?)?$", re.I)


def to_number(v):
    """'1,234' -> 1234 ; '12.5%' -> 0.125 ; '₹3.4K' -> 3400 ; '00:01:23' -> 83 ; '-' -> nan"""
    if v is None:
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip()
    if s.lower() in _NULLS:
        return np.nan
    if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", s):
        parts = [int(p) for p in s.split(":")]
        return float(parts[0] * 60 + parts[1]) if len(parts) == 2 else float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    m = _DUR_RE.match(s)
    if m and any(m.groups()) and re.search(r"[hms]", s, re.I):
        h, mi, se = m.groups()
        return float(int(h or 0) * 3600 + int(mi or 0) * 60 + float(se or 0))
    pct = s.endswith("%")
    s2 = s.replace("\u00a0", " ").rstrip("%").strip()
    if s2.startswith("(") and s2.endswith(")"):
        s2 = "-" + s2[1:-1]
    m = _NUM_RE.match(s2)
    if not m:
        return np.nan
    num = m.group(1).replace(",", "").replace(" ", "")
    try:
        x = float(num)
    except ValueError:
        return np.nan
    suf = (m.group(2) or "").lower()
    x *= {"k": 1e3, "m": 1e6, "b": 1e9, "lac": 1e5, "lakh": 1e5, "cr": 1e7, "crore": 1e7}.get(suf, 1)
    if pct:
        x /= 100.0
    return x


def numeric_share(series: pd.Series) -> float:
    vals = series.dropna()
    vals = vals[vals.astype(str).str.strip().str.lower().map(lambda x: x not in _NULLS)]
    if len(vals) == 0:
        return 0.0
    return float(vals.map(lambda x: not np.isnan(to_number(x))).mean())


def parse_dates(series: pd.Series, default_year: int | None = None) -> pd.Series:
    s = series.astype(str).str.strip()
    # "01-Jun 09:41" / "Jun 1" – no year in the value: add the report's year
    if default_year and s.str.contains(r"\d").mean() > 0.8 and not s.str.contains(r"(?:19|20)\d\d").any() \
            and s.str.contains(r"[A-Za-z]{3}").mean() > 0.8:
        s = s.str.replace(r"^(\d{1,2})[-/ ]([A-Za-z]{3,9})", r"\1 \2", regex=True)
        s = s.str.replace(r"^(\d{1,2} [A-Za-z]{3,9}|[A-Za-z]{3,9} \d{1,2})", rf"\1 {default_year}", regex=True)
    # GA4 yyyymmdd
    if s.str.fullmatch(r"\d{8}").mean() > 0.8:
        return pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    # Excel serials
    if pd.api.types.is_numeric_dtype(series) and series.dropna().between(20000, 80000).mean() > 0.8:
        return pd.to_datetime(series, unit="D", origin="1899-12-30", errors="coerce")
    # ranges like "Dec 1, 2026 - Dec 7, 2026": take the start
    s = s.str.split(r"\s+[-–to]+\s+", n=1, regex=True).str[0]
    out = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=False)
    if out.isna().mean() > 0.5:
        out2 = pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=True)
        if out2.notna().sum() > out.notna().sum():
            out = out2
    return out


# ---------------------------------------------------------------- grids → tables

def _drop_empty(grid: pd.DataFrame) -> pd.DataFrame:
    g = grid.copy()
    g = g.map(lambda x: np.nan if (x is None or (isinstance(x, str) and x.strip() == "")) else x)
    g = g.dropna(how="all").dropna(axis=1, how="all")
    return g.reset_index(drop=True)


def _row_is_header(row: pd.Series, next_rows: pd.DataFrame) -> float:
    vals = [v for v in row.tolist() if not (isinstance(v, float) and np.isnan(v))]
    if len(vals) < 2:
        return -1
    textish = sum(1 for v in vals if isinstance(v, str) and np.isnan(to_number(v)))
    if textish < max(2, 0.6 * len(vals)):
        return -1
    known = sum(1 for v in vals if isinstance(v, str) and (match_metric(v) or match_dimension(v) or is_date_name(v)))
    numeric_below = 0
    if len(next_rows):
        numeric_below = sum(numeric_share(next_rows[c]) > 0.6 for c in next_rows.columns)
    return textish + 3 * known + numeric_below + 0.5 * len(vals)


def _blank_to_nan(grid: pd.DataFrame) -> pd.DataFrame:
    g = grid.copy()
    g = g.map(lambda x: np.nan if (x is None or (isinstance(x, str) and x.strip() == "")) else x)
    g.index = range(len(g))
    g.columns = range(g.shape[1])
    return g


def _split_on_blank(g: pd.DataFrame, axis: int) -> list[pd.DataFrame]:
    """Split on fully-blank rows (axis=0) or columns (axis=1)."""
    filled = g.notna().any(axis=1 - axis).tolist()
    parts, cur = [], []
    for i, f in enumerate(filled):
        if f:
            cur.append(i)
        elif cur:
            parts.append(cur)
            cur = []
    if cur:
        parts.append(cur)
    return [g.iloc[p, :] if axis == 0 else g.iloc[:, p] for p in parts]


def _is_title_row(row) -> bool:
    vals = [v for v in row if not (isinstance(v, float) and np.isnan(v))]
    return len(vals) == 1 and isinstance(vals[0], str)


def _kpi_block(b: pd.DataFrame):
    """Two rows – labels over values – e.g. 'Total Spend | Total Leads' / '40000 | 25'. Returns (title, 1-row df) or None."""
    rows = [r for r in b.values.tolist()]
    title = None
    while rows and _is_title_row(rows[0]):
        title = next(v for v in rows[0] if isinstance(v, str))
        rows = rows[1:]
    if len(rows) != 2:
        return None
    lab, val = rows
    pos_l = [j for j, v in enumerate(lab) if not (isinstance(v, float) and np.isnan(v))]
    pos_v = [j for j, v in enumerate(val) if not (isinstance(v, float) and np.isnan(v))]
    if len(pos_l) < 2 or not set(pos_v) <= set(pos_l):
        return None
    if not all(isinstance(lab[j], str) and np.isnan(to_number(lab[j])) for j in pos_l):
        return None
    if sum(not np.isnan(to_number(val[j])) for j in pos_v) < 0.6 * len(pos_l):
        return None
    return title, pd.DataFrame([{str(lab[j]).strip(): val[j] for j in pos_v}])


def find_regions(grid: pd.DataFrame) -> list[tuple[str | None, pd.DataFrame, bool]]:
    """Cut a sheet into separate tables: blank rows/columns separate them; side-by-side tables are split too.
    Returns (title, frame, is_kpi)."""
    out = []

    def rec(b: pd.DataFrame, depth=0):
        if b.empty or b.notna().sum().sum() == 0 or depth > 12:
            return
        rparts = _split_on_blank(b, 0)
        if len(rparts) > 1:
            for p in rparts:
                rec(p, depth + 1)
            return
        k = _kpi_block(b.loc[:, b.notna().any(axis=0)])
        if k:
            out.append((k[0], k[1], True))
            return
        cparts = _split_on_blank(b, 1)
        if len(cparts) > 1:
            for p in cparts:
                rec(p, depth + 1)
            return
        # side-by-side tables whose separator column is blank everywhere except in a title row
        if len(b) > 2 and _is_title_row(b.iloc[0].tolist()) is False:
            below = _split_on_blank(b.iloc[1:], 1)
            if len(below) > 1:
                top = b.iloc[0]
                for p in below:
                    cols = p.columns
                    titled = pd.concat([top[cols].to_frame().T, p])
                    rec(titled, depth + 1)
                return
        rows = b.values.tolist()
        title = None
        while rows and _is_title_row(rows[0]) and len(rows) > 1:
            title = next(v for v in rows[0] if isinstance(v, str))
            b = b.iloc[1:]
            rows = rows[1:]
        if len(b) >= 2 or (len(b) == 1 and not _is_title_row(rows[0])):
            out.append((title, b, False))

    g = _blank_to_nan(grid)
    rec(g)
    # attach a lone title region to the region that follows it
    merged, pending = [], None
    for title, f, kpi in out:
        if len(f) == 1 and _is_title_row(f.values.tolist()[0]) and not kpi:
            pending = next(v for v in f.values.tolist()[0] if isinstance(v, str))
            continue
        merged.append((title or pending, f, kpi))
        pending = None
    return merged


def cross_channel_table(df: pd.DataFrame) -> bool:
    """A summary table whose rows are channels (WhatsApp / Email / LinkedIn …) – the channel sheets already cover it."""
    for c in df.columns:
        vals = df[c].dropna().astype(str).str.strip()
        if len(vals) >= 2 and not vals.str.contains("/").any():
            found = vals.str.lower().str.extract(CROSS_CHANNEL_RE)[0]
            if found.notna().mean() >= 0.6 and found.dropna().nunique() >= 2:
                return True
    return False


def split_grid_into_tables(grid: pd.DataFrame) -> list[pd.DataFrame]:
    """Back-compatible: all tables of a sheet (titles dropped)."""
    out = []
    for title, region, kpi in find_regions(grid):
        out += [region] if kpi else _tables_in_region(region)
    return out


def _tables_in_region(grid: pd.DataFrame) -> list[pd.DataFrame]:
    """Find header rows and return DataFrames with proper columns."""
    g = _drop_empty(grid)
    if g.empty:
        return []
    # "Metric | Value | vs previous period" blocks: the metric names are rows, read the Value column
    hdr = [norm(str(x)) for x in g.iloc[0].tolist()]
    if g.shape[1] >= 2 and hdr[0] in ("metric", "metrics", "kpi", "measure", "kpis") and "value" in hdr:
        vi, body = hdr.index("value"), g.iloc[1:]
        pairs = {str(k).strip(): v for k, v in zip(body.iloc[:, 0], body.iloc[:, vi]) if match_metric(str(k))}
        if len(pairs) >= 2:
            return [pd.DataFrame([pairs])]
    # key/value summary sheets (2 columns: metric | value)
    if g.shape[1] == 2:
        keys = g.iloc[:, 0].astype(str)
        hits = keys.map(lambda k: match_metric(k) is not None).sum()
        if hits >= 2 and hits >= 0.4 * len(g):
            pairs = {str(k).strip(): v for k, v in zip(g.iloc[:, 0], g.iloc[:, 1]) if match_metric(str(k))}
            return [pd.DataFrame([pairs])]

    best_i, best_score = None, -1
    for i in range(min(40, len(g))):
        sc = _row_is_header(g.iloc[i], g.iloc[i + 1:i + 6])
        if sc > best_score:
            best_i, best_score = i, sc
    if best_i is None or best_score < 0:
        return []
    header = [str(h).strip() if not (isinstance(h, float) and np.isnan(h)) else f"col_{j}" for j, h in enumerate(g.iloc[best_i])]
    # de-duplicate header names
    seen = {}
    for j, h in enumerate(header):
        if h in seen:
            seen[h] += 1
            header[j] = f"{h}_{seen[h]}"
        else:
            seen[h] = 0
    body = g.iloc[best_i + 1:].copy()
    body.columns = header
    body = body.dropna(how="all")
    # rows above the header may hold another table (key/value metadata) – try them
    out = [body.reset_index(drop=True)]
    above = g.iloc[:best_i]
    if len(above) >= 3:
        out += _tables_in_region(above)
    return out


def clean_table(df: pd.DataFrame, source: str, part: str,
                ai_mapper: Callable[[list[str], list[list]], dict] | None = None,
                default_year: int | None = None, sheet: str = "") -> Table | None:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, [c for c in df.columns if not c.lower().startswith("unnamed")] or df.columns]
    if df.empty:
        return None

    metric_map, dim_map, date_col = {}, {}, None
    for c in df.columns:
        if date_col is None and is_date_name(c):
            parsed = parse_dates(df[c], default_year)
            if parsed.notna().mean() > 0.6:
                date_col = c
                continue
        m = match_metric(c)
        if m and m not in metric_map and numeric_share(df[c]) > 0.5:
            metric_map[m] = c
            continue
        d = match_dimension(c)
        labelled = df[c].dropna().astype(str).str.contains(r"[A-Za-z]{2}").mean() > 0.6   # "30 Days", "Week 1"
        mostly_empty = df[c].map(lambda v: v is None or (isinstance(v, float) and np.isnan(v))
                                 or str(v).strip().lower() in ("", "nan", "none")).mean() > 0.5   # e.g. a picture column
        if d and d not in dim_map and not mostly_empty and (numeric_share(df[c]) < 0.8 or (norm(c) in DIMENSION_SYNONYMS[d] and labelled)):
            dim_map[d] = c

    # unnamed date columns
    if date_col is None:
        for c in df.columns:
            if c in metric_map.values() or c in dim_map.values():
                continue
            if df[c].dtype == object and numeric_share(df[c]) < 0.5:
                parsed = parse_dates(df[c], default_year)
                if parsed.notna().mean() > 0.8 and parsed.dt.year.between(2000, 2100).mean() > 0.8:
                    date_col = c
                    break

    unknown_numeric = [c for c in df.columns if c not in metric_map.values() and c != date_col
                       and c not in dim_map.values() and numeric_share(df[c]) > 0.7]
    if ai_mapper and (not metric_map or len(unknown_numeric) >= 2):
        try:
            sample = df.head(5).astype(str).values.tolist()
            extra = ai_mapper(list(df.columns), sample) or {}
            for orig, canon in extra.items():
                if orig in df.columns and canon in METRIC_SYNONYMS and canon not in metric_map and numeric_share(df[orig]) > 0.5:
                    metric_map[canon] = orig
                elif orig in df.columns and canon in DIMENSION_SYNONYMS and canon not in dim_map:
                    dim_map[canon] = orig
                elif orig in df.columns and canon == "date" and date_col is None:
                    date_col = orig
        except Exception:
            pass

    if not metric_map:
        return None

    # generic dimension = first text column left
    if not dim_map:
        for c in df.columns:
            if c in metric_map.values() or c == date_col:
                continue
            if numeric_share(df[c]) < 0.3 and df[c].notna().mean() > 0.5:
                dim_map["item"] = c
                break

    # drop total rows
    first_dim = next(iter(dim_map.values()), None)
    if first_dim is not None:
        df = df[~df[first_dim].astype(str).str.match(_TOTAL_RE)]
    elif date_col is not None:
        df = df[~df[date_col].astype(str).str.match(_TOTAL_RE)]

    clean = pd.DataFrame(index=df.index)
    if date_col:
        clean["date"] = parse_dates(df[date_col], default_year)
    for key, c in dim_map.items():
        clean[key] = df[c].astype(str).str.strip().replace({"nan": np.nan})
    for m, c in metric_map.items():
        clean[m] = df[c].map(to_number)
        if m in {"ctr", "open_rate", "bounce_rate", "engagement_rate"}:
            raw_has_pct = df[c].astype(str).str.contains("%").mean() > 0.5
            if not raw_has_pct and clean[m].median(skipna=True) > 1:
                clean[m] = clean[m] / 100.0
    notes = []
    # GA4: automatically collected events are not business conversions
    if "event" in dim_map and "conversions" in clean.columns:
        auto = clean["event"].astype(str).str.strip().str.lower().isin(AUTO_EVENTS)
        if auto.any():
            notes.append(f"{source} [{part}]: left {', '.join(sorted(clean.loc[auto, 'event'].astype(str).unique()))} out of conversions "
                         "(automatic GA4 events, not business conversions)")
            clean.loc[auto, "conversions"] = np.nan
    # content tables: one row per post → posts count
    if ({"seo_score", "word_count"} & set(metric_map)) and "posts" not in metric_map and ("post" in dim_map or date_col):
        clean["posts"] = 1.0
        metric_map["posts"] = "(one per row)"
    metric_cols = list(metric_map)
    clean = clean.dropna(subset=metric_cols, how="all")
    if date_col:
        clean = clean[clean["date"].notna()]
    if clean.empty:
        return None

    if date_col:
        kind, group = "timeseries", "date" + ("|" + "|".join(dim_map) if dim_map else "")
    elif dim_map:
        kind, group = "breakdown", "|".join(dim_map)
    else:
        kind, group = "summary", "summary"
    return Table(source=source, part=part, raw=df.reset_index(drop=True), clean=clean.reset_index(drop=True),
                 metric_map=metric_map, dim_map=dim_map, date_col=date_col, kind=kind, group=group, sheet=sheet, notes=notes)


# ---------------------------------------------------------------- file readers

def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _text_to_grids(text: str) -> list[tuple[str, pd.DataFrame]]:
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    blocks, cur = [], []
    for ln in lines:
        if ln.strip().strip(",;\t").strip() == "":
            if cur:
                blocks.append(cur)
                cur = []
        else:
            cur.append(ln)
    if cur:
        blocks.append(cur)
    grids = []
    for bi, block in enumerate(blocks):
        sample = "\n".join(block[:20])
        try:
            delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delim = "\t" if sample.count("\t") > sample.count(",") else ","
        rows = list(csv.reader(block, delimiter=delim))
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        grids.append((f"block {bi + 1}", pd.DataFrame(rows, dtype=object)))
    # merge consecutive single-line blocks back? (metadata lines are harmless: they fail header detection)
    return grids


def _pdf_grids(data: bytes) -> list[tuple[str, pd.DataFrame]]:
    import pdfplumber
    grids = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pi, page in enumerate(pdf.pages[:40]):
            for ti, t in enumerate(page.extract_tables() or []):
                if t and len(t) > 1:
                    grids.append((f"page {pi + 1} table {ti + 1}", pd.DataFrame(t, dtype=object)))
    return grids


def read_grids(name: str, data: bytes) -> list[tuple[str, str, pd.DataFrame]]:
    """Return (source, part, grid) for every sheet/block in a file (recurses into zips)."""
    ext = Path(name).suffix.lower()
    out = []
    if ext == ".zip":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for info in z.infolist():
                if info.is_dir() or Path(info.filename).suffix.lower() not in TABLE_EXT - {".zip"}:
                    continue
                for src, part, g in read_grids(info.filename, z.read(info)):
                    out.append((f"{name} › {src}", part, g))
        return out
    if ext in (".xlsx", ".xlsm", ".xls"):
        sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=object)
        return [(name, sh, g) for sh, g in sheets.items()]
    if ext == ".json":
        obj = json.loads(_decode(data))
        frames = []
        def walk(o, path="root"):
            if isinstance(o, list) and o and all(isinstance(x, dict) for x in o):
                frames.append((path, pd.json_normalize(o)))
            elif isinstance(o, dict):
                for k, v in o.items():
                    walk(v, f"{path}.{k}")
        walk(obj)
        for path, f in frames:
            grid = pd.concat([pd.DataFrame([f.columns.tolist()]), pd.DataFrame(f.values)], ignore_index=True)
            out.append((name, path, grid.astype(object)))
        return out
    if ext == ".pdf":
        return [(name, part, g) for part, g in _pdf_grids(data)]
    return [(name, part, g) for part, g in _text_to_grids(_decode(data))]


def _guess_year(*texts) -> int | None:
    years = re.findall(r"\b(20[1-4]\d)\b", " ".join(str(t) for t in texts))
    return int(max(set(years), key=years.count)) if years else None


def parse_file(name: str, data: bytes, ai_mapper=None, default_year: int | None = None) -> tuple[list[Table], list[str]]:
    tables, notes = [], []
    try:
        grids = read_grids(name, data)
    except Exception as e:  # noqa: BLE001
        return [], [f"{name}: could not read file ({e})"]
    for src, part, grid in grids:
        head_text = " ".join(str(v) for v in grid.head(6).values.ravel() if str(v) != "nan")
        year = _guess_year(name, part, head_text) or default_year
        skipped_cross = False
        for title, region, kpi in find_regions(grid):
            if not kpi and cross_channel_table(region):
                skipped_cross = True
                continue
            frames = [region] if kpi else _tables_in_region(region)
            for df in frames:
                if cross_channel_table(df):
                    skipped_cross = True
                    continue
                label = f"{part} › {title}" if title else str(part)
                t = clean_table(df, src, label, ai_mapper, year, sheet=str(part))
                if t:
                    tables.append(t)
                    notes += t.notes
        if skipped_cross:
            notes.append(f"{src} [{part}]: cross-channel summary table not double-counted (each channel is analysed from its own data)")
    if not tables:
        notes.append(f"{name}: no metric columns recognised – kept as raw data only")
    return tables, notes

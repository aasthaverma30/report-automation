"""Per-channel analysis: totals, derived KPIs, funnels, trends, breakdowns, insights."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .channels import (CHANNELS, LOWER_IS_BETTER, METRIC_LABELS, MONEY_METRICS, PERCENT_METRICS, RATE_METRICS)
from .parsers import Table

ADDITIVE_PRIORITY = ["conversions", "leads", "clicks", "opens", "reads", "sessions", "users", "impressions", "delivered", "sent"]


def _safe_div(a, b):
    try:
        if a is None or b is None or b == 0 or (isinstance(b, float) and math.isnan(b)) or (isinstance(a, float) and math.isnan(a)):
            return None
        return float(a) / float(b)
    except Exception:  # noqa: BLE001
        return None


def _clean_num(x):
    if x is None:
        return None
    try:
        x = float(x)
    except Exception:  # noqa: BLE001
        return None
    return None if math.isnan(x) or math.isinf(x) else x


CURRENCY = "₹"


def fmt_value(metric: str, v, currency: str | None = None) -> str:
    currency = currency or CURRENCY
    if v is None:
        return "–"
    if metric in PERCENT_METRICS:
        return f"{v * 100:.1f}%" if abs(v) < 10 else f"{v * 100:,.0f}%"
    if metric in MONEY_METRICS:
        return f"{currency}{v:,.2f}" if abs(v) < 100 else f"{currency}{v:,.0f}"
    if metric == "position":
        return f"{v:.1f}"
    if metric == "roas":
        return f"{v:.2f}x"
    if metric == "avg_engagement_time":
        return f"{int(v // 60)}m {int(v % 60):02d}s"
    if abs(v) >= 1e6:
        return f"{v / 1e6:.2f}M"
    if abs(v) >= 1e4:
        return f"{v / 1e3:.1f}K"
    return f"{v:,.0f}" if float(v).is_integer() or abs(v) >= 100 else f"{v:,.2f}"


def _weighted(df: pd.DataFrame, metric: str, weight_pref=("impressions", "sessions", "delivered", "sent", "clicks")):
    s = df[metric].dropna()
    if s.empty:
        return None
    for w in weight_pref:
        if w in df.columns and df.loc[s.index, w].fillna(0).sum() > 0:
            ww = df.loc[s.index, w].fillna(0)
            return float((s * ww).sum() / ww.sum())
    return float(s.mean())


def _group_frames(tables: list[Table]) -> dict[str, pd.DataFrame]:
    groups: dict[str, list[pd.DataFrame]] = {}
    for t in tables:
        groups.setdefault(t.group, []).append(t.clean)
    out = {}
    for g, frames in groups.items():
        df = pd.concat(frames, ignore_index=True, sort=False)
        df = df.drop_duplicates()
        out[g] = df
    return out


def compute_totals(tables: list[Table]) -> dict:
    groups = _group_frames(tables)
    totals = {}
    all_metrics = {m for t in tables for m in t.metric_map}
    for m in all_metrics:
        cands = []
        for g, df in groups.items():
            if m not in df.columns or df[m].notna().sum() == 0:
                continue
            if m in RATE_METRICS:
                cands.append((len(df), _weighted(df, m)))
            elif g == "summary":
                # several summary blocks (account total, one per campaign…) overlap: the largest is the most inclusive
                cands.append((df[m].max(skipna=True), df[m].max(skipna=True)))
            else:
                cands.append((df[m].sum(skipna=True), df[m].sum(skipna=True)))
        if cands:
            if m in RATE_METRICS:
                totals[m] = max(cands, key=lambda x: x[0])[1]   # rate from the largest table
            else:
                totals[m] = max(cands, key=lambda x: x[0])[1]   # largest partition = most complete
    return {k: _clean_num(v) for k, v in totals.items()}


def derive(channel: str, t: dict) -> dict:
    g = t.get
    d = {}
    # WhatsApp tools report "attempted" before "sent": delivery is measured against what you tried to send
    d["delivery_rate"] = _safe_div(g("delivered"), g("attempted") or g("sent"))
    base = g("delivered") or g("sent")
    if channel == "email":
        d["open_rate"] = _safe_div(g("opens"), base) or g("open_rate")
        d["ctr"] = _safe_div(g("clicks"), base) or g("ctr")
        d["ctor"] = _safe_div(g("clicks"), g("opens"))
        d["bounce_rate"] = _safe_div(g("bounces"), g("sent")) or g("bounce_rate")
        d["unsub_rate"] = _safe_div(g("unsubscribes"), base)
        d["conversion_rate"] = _safe_div(g("conversions"), g("clicks"))
    elif channel == "whatsapp":
        d["read_rate"] = _safe_div(g("reads"), base)
        d["reply_rate"] = _safe_div(g("replies"), base)
        d["ctr"] = _safe_div(g("clicks"), base) or g("ctr")
        d["conversion_rate"] = _safe_div(g("conversions"), base)
    elif channel == "ga4":
        d["engagement_rate"] = _safe_div(g("engaged_sessions"), g("sessions")) or g("engagement_rate")
        d["bounce_rate"] = g("bounce_rate") if g("bounce_rate") is not None else (1 - d["engagement_rate"] if d["engagement_rate"] is not None else None)
        d["conversion_rate"] = _safe_div(g("conversions"), g("sessions"))
        d["avg_engagement_time"] = g("avg_engagement_time")
    else:
        d["ctr"] = _safe_div(g("clicks"), g("impressions")) or g("ctr")
        d["engagement_rate"] = _safe_div(g("engagements"), g("impressions")) or g("engagement_rate")
        d["conversion_rate"] = _safe_div(g("conversions") or g("leads"), g("clicks"))
        d["lead_form_rate"] = _safe_div(g("leads"), g("clicks"))
        if channel in ("gsc", "bing"):
            d["position"] = g("position")
    d["cpc"] = _safe_div(g("spend"), g("clicks")) or g("cpc")
    d["cpm"] = (_safe_div(g("spend"), g("impressions")) or 0) * 1000 or g("cpm")
    d["cpl"] = _safe_div(g("spend"), g("leads")) or g("cpl")
    d["cost_per_conversion"] = _safe_div(g("spend"), g("conversions"))
    d["roas"] = _safe_div(g("revenue"), g("spend"))
    return {k: _clean_num(v) for k, v in d.items() if _clean_num(v) is not None and v != 0}


def build_funnel(channel: str, totals: dict) -> list[dict]:
    stages = [s for s in CHANNELS[channel]["funnel"] if totals.get(s)]
    if channel in ("linkedin", "other") and "leads" in stages and "conversions" in stages and totals["conversions"] >= totals["leads"] * 0.999:
        stages.remove("conversions")
    out, top, prev = [], None, None
    for s in stages:
        v = totals[s]
        top = top or v
        out.append({"stage": s, "label": METRIC_LABELS.get(s, s), "value": v,
                    "pct_of_top": _safe_div(v, top), "step_rate": _safe_div(v, prev) if prev else None})
        prev = v
    return out if len(out) >= 2 else []


def build_timeseries(tables: list[Table]) -> dict:
    ts_tables = [t for t in tables if t.kind == "timeseries"]
    if not ts_tables:
        return {}
    groups = _group_frames(ts_tables)
    # choose the group with the widest date coverage (then most rows)
    best = max(groups.values(), key=lambda df: (df["date"].nunique(), len(df)))
    df = best.copy()
    metrics = [c for c in df.columns if c in METRIC_LABELS and c != "date"]
    add = [m for m in metrics if m not in RATE_METRICS]
    rates = [m for m in metrics if m in RATE_METRICS]
    span = (df["date"].max() - df["date"].min()).days if len(df) else 0
    rule, gran = (None, "day")
    if span > 730:
        rule, gran = "MS", "month"
    elif span > 120:
        rule, gran = "W-MON", "week"
    df = df.set_index("date")
    if rule:
        agg = df[add].resample(rule).sum(min_count=1) if add else pd.DataFrame()
    else:
        agg = df[add].groupby(level=0).sum(min_count=1) if add else pd.DataFrame()
    for r in rates:
        s = df[r].groupby(df.index if not rule else pd.Grouper(freq=rule)).mean()
        agg[r] = s
    agg = agg.sort_index()
    agg = agg.dropna(how="all")
    if len(agg) < 2:
        return {}
    series = {m: [_clean_num(v) for v in agg[m].tolist()] for m in agg.columns}
    return {"dates": [d.strftime("%Y-%m-%d") for d in agg.index], "series": series, "granularity": gran}


def trend_changes(ts: dict) -> dict:
    out = {}
    if not ts:
        return out
    n = len(ts["dates"])
    if n < 4:
        return out
    h = n // 2
    for m, vals in ts["series"].items():
        a = [v for v in vals[:h] if v is not None]
        b = [v for v in vals[h:] if v is not None]
        if not a or not b:
            continue
        if m in RATE_METRICS:
            va, vb = np.mean(a), np.mean(b)
        else:
            va, vb = np.mean(a), np.mean(b)   # mean per period so unequal halves compare fairly
        ch = _safe_div(vb - va, va)
        if ch is not None:
            out[m] = ch
    return out


def _row_rates(channel: str, df: pd.DataFrame) -> pd.DataFrame:
    def col(c):
        return df[c] if c in df.columns else None
    base = col("delivered") if col("delivered") is not None else col("sent")
    with np.errstate(divide="ignore", invalid="ignore"):
        if channel == "email" and base is not None:
            if col("opens") is not None:
                df["open_rate_calc"] = df["opens"] / base
            if col("clicks") is not None:
                df["ctr_calc"] = df["clicks"] / base
        elif channel == "whatsapp" and base is not None:
            if col("reads") is not None:
                df["read_rate"] = df["reads"] / base
            if col("replies") is not None:
                df["reply_rate"] = df["replies"] / base
        elif channel == "ga4" and col("sessions") is not None:
            if col("engaged_sessions") is not None:
                df["engagement_rate_calc"] = df["engaged_sessions"] / df["sessions"]
            if col("conversions") is not None:
                df["conversion_rate"] = df["conversions"] / df["sessions"]
        else:
            if col("clicks") is not None and col("impressions") is not None:
                df["ctr_calc"] = df["clicks"] / df["impressions"]
            if col("spend") is not None and col("clicks") is not None:
                df["cpc_calc"] = df["spend"] / df["clicks"]
            if col("spend") is not None and col("leads") is not None:
                df["cpl_calc"] = df["spend"] / df["leads"]
    # prefer calculated rates over reported ones
    for calc in [c for c in df.columns if c.endswith("_calc")]:
        tgt = calc[:-5]
        df[tgt] = df[calc].where(df[calc].notna(), df[tgt] if tgt in df.columns else np.nan)
        df = df.drop(columns=calc)
    return df.replace([np.inf, -np.inf], np.nan)


def primary_metric(cols) -> str | None:
    for m in ADDITIVE_PRIORITY:
        if m in cols:
            return m
    return None


def build_breakdowns(channel: str, tables: list[Table]) -> list[dict]:
    dims: dict[str, list[pd.DataFrame]] = {}
    for t in tables:
        for d in t.dim_map:
            dims.setdefault(d, []).append(t.clean)
    out = []
    for d, frames in dims.items():
        df = pd.concat(frames, ignore_index=True, sort=False).drop_duplicates()
        df = df[df[d].notna() & (df[d].astype(str).str.len() > 0)]
        metrics = [c for c in df.columns if c in METRIC_LABELS]
        add = [m for m in metrics if m not in RATE_METRICS]
        rates = [m for m in metrics if m in RATE_METRICS]
        if not add and not rates:
            continue
        agg = df.groupby(d)[add].sum(min_count=1) if add else pd.DataFrame(index=df[d].unique())
        for r in rates:
            w = "impressions" if "impressions" in df.columns else None
            if w:
                tmp = df[[d, r, w]].dropna()
                tmp["_wx"] = tmp[r] * tmp[w]
                g = tmp.groupby(d)
                agg[r] = g["_wx"].sum() / g[w].sum().replace(0, np.nan)
            else:
                agg[r] = df.groupby(d)[r].mean()
        agg = _row_rates(channel, agg.reset_index())
        pm = primary_metric(agg.columns) or (rates[0] if rates else None)
        if pm is None:
            continue
        asc = pm in LOWER_IS_BETTER
        agg = agg.sort_values(pm, ascending=asc, na_position="last")
        cols = [d] + [c for c in agg.columns if c != d]
        rows = []
        for _, r in agg.head(50).iterrows():
            rows.append({c: (_clean_num(r[c]) if c != d else str(r[c])) for c in cols})
        out.append({"dimension": d, "label": d.replace("_", " ").title(), "columns": cols,
                    "metric_labels": {c: METRIC_LABELS.get(c, c.replace("_", " ").title()) for c in cols},
                    "rows": rows, "primary": pm, "row_count": int(len(agg))})
    return out


def opportunities_search(tables: list[Table]) -> list[dict]:
    """Striking-distance queries/pages: position 4-20, big impressions, CTR below average."""
    out = []
    for t in tables:
        key = "query" if "query" in t.dim_map else ("page" if "page" in t.dim_map else None)
        df = t.clean
        if not key or not {"impressions", "position"} <= set(df.columns):
            continue
        df = df.dropna(subset=["impressions", "position"]).copy()
        if "clicks" in df.columns:
            df["ctr"] = df["clicks"] / df["impressions"].replace(0, np.nan)
        if df.empty:
            continue
        thr = df["impressions"].quantile(0.6)
        cand = df[(df["position"].between(4, 20)) & (df["impressions"] >= thr)]
        if "ctr" in df.columns:
            cand = cand[cand["ctr"] <= df["ctr"].median()]
        for _, r in cand.sort_values("impressions", ascending=False).head(10).iterrows():
            out.append({"type": key, "item": r[key], "impressions": _clean_num(r["impressions"]),
                        "clicks": _clean_num(r.get("clicks")), "position": _clean_num(r["position"]),
                        "ctr": _clean_num(r.get("ctr"))})
    seen, uniq = set(), []
    for o in out:
        if (o["type"], o["item"]) not in seen:
            seen.add((o["type"], o["item"]))
            uniq.append(o)
    return uniq[:12]


def build_insights(channel: str, totals: dict, derived: dict, trend: dict, breakdowns: list, opps: list) -> list[dict]:
    cfg = CHANNELS[channel]
    ins = []
    for m, bench in cfg["benchmarks"].items():
        v = derived.get(m, totals.get(m))
        if v is None or (m in MONEY_METRICS and CURRENCY.strip() != "$"):
            continue   # cost benchmarks are USD; skip them for other currencies
        lower = m in LOWER_IS_BETTER
        ratio = v / bench if bench else 1
        good = ratio <= 1 if lower else ratio >= 1
        gap = abs(ratio - 1)
        if gap < 0.1:
            sev, word = "info", "in line with"
        elif good:
            sev, word = "good", "better than"
        else:
            sev, word = ("critical" if gap > 0.4 else "warning"), "worse than"
        ins.append({"severity": sev, "metric": m,
                    "text": f"{METRIC_LABELS.get(m, m)} is {fmt_value(m, v)} – {word} the typical benchmark of {fmt_value(m, bench)}."})
    for m, ch in sorted(trend.items(), key=lambda x: -abs(x[1]))[:4]:
        if abs(ch) < 0.12 or m in {"position"} and abs(ch) < 0.05:
            continue
        up = ch > 0
        good = (not up) if m in LOWER_IS_BETTER else up
        ins.append({"severity": "good" if good else "warning", "metric": m,
                    "text": f"{METRIC_LABELS.get(m, m)} {'rose' if up else 'fell'} {abs(ch) * 100:.0f}% in the second half of the period vs the first half."})
    for b in breakdowns[:3]:
        pm, rows, dim = b["primary"], b["rows"], b["label"]
        if not rows or pm in RATE_METRICS:
            continue
        total = sum(r.get(pm) or 0 for r in rows)
        top = rows[0]
        if total and top.get(pm):
            share = top[pm] / total
            ins.append({"severity": "info", "metric": pm,
                        "text": f"Top {dim.lower()}: “{str(top[b['dimension']])[:70]}” drives {share * 100:.0f}% of {METRIC_LABELS.get(pm, pm).lower()} ({fmt_value(pm, top[pm])})."})
            if len(rows) >= 5 and share > 0.5:
                ins.append({"severity": "warning", "metric": pm,
                            "text": f"Concentration risk: one {dim.lower()} delivers over half of all {METRIC_LABELS.get(pm, pm).lower()}."})
        rate = next((r for r in ("conversion_rate", "ctr", "open_rate", "read_rate", "reply_rate", "engagement_rate") if r in b["columns"]), None)
        if rate and len(rows) >= 3:
            vol = [r for r in rows if (r.get(pm) or 0) > 0 and r.get(rate) is not None]
            if len(vol) >= 3:
                best = max(vol, key=lambda r: r[rate])
                worst = min(vol[:max(3, len(vol) // 2)], key=lambda r: r[rate])
                ins.append({"severity": "good", "metric": rate,
                            "text": f"Best {METRIC_LABELS.get(rate, rate).lower()} by {dim.lower()}: “{str(best[b['dimension']])[:60]}” at {fmt_value(rate, best[rate])}."})
                if worst is not best:
                    ins.append({"severity": "warning", "metric": rate,
                                "text": f"Weak spot: “{str(worst[b['dimension']])[:60]}” has volume but only {fmt_value(rate, worst[rate])} {METRIC_LABELS.get(rate, rate).lower()}."})
    if opps:
        imp = sum(o["impressions"] or 0 for o in opps)
        ins.append({"severity": "warning", "metric": "position",
                    "text": f"{len(opps)} {opps[0]['type']}s sit on positions 4–20 with {fmt_value('impressions', imp)} impressions and below-median CTR – striking-distance SEO wins."})
    base = totals.get("attempted") or totals.get("sent")
    if channel == "whatsapp" and totals.get("failed") and base:
        fr = min(1.0, totals["failed"] / base)
        if fr > 0.05:
            ins.append({"severity": "critical" if fr > 0.15 else "warning", "metric": "failed",
                        "text": f"{fr * 100:.1f}% of WhatsApp messages failed ({fmt_value('failed', totals['failed'])} of "
                                f"{fmt_value('sent', base)} {'attempted' if totals.get('attempted') else 'sent'}) – "
                                "check opt-ins, number quality and template status."})
    return ins


def kpi_cards(channel: str, totals: dict, derived: dict, trend: dict) -> list[dict]:
    cfg = CHANNELS[channel]
    cards = []
    for m in cfg["headline"]:
        v = totals.get(m) if m not in derived else derived[m]
        if v is None:
            v = totals.get(m)
        if v is None:
            continue
        cards.append({"metric": m, "label": METRIC_LABELS.get(m, m), "value": v, "display": fmt_value(m, v),
                      "trend": trend.get(m), "lower_is_better": m in LOWER_IS_BETTER})
    for m in ["delivery_rate", "open_rate", "read_rate", "reply_rate", "ctr", "ctor", "engagement_rate", "conversion_rate",
              "bounce_rate", "position", "cpc", "cpl", "cost_per_conversion", "roas"]:
        if m in derived and not any(c["metric"] == m for c in cards):
            bench = cfg["benchmarks"].get(m)
            if m in MONEY_METRICS and CURRENCY.strip() != "$":
                bench = None
            cards.append({"metric": m, "label": METRIC_LABELS.get(m, m), "value": derived[m], "display": fmt_value(m, derived[m]),
                          "trend": trend.get(m), "benchmark": bench, "benchmark_display": fmt_value(m, bench) if bench else None,
                          "lower_is_better": m in LOWER_IS_BETTER})
    return cards


def combined_clean(tables: list[Table]) -> pd.DataFrame:
    frames = []
    for t in tables:
        f = t.clean.copy()
        f.insert(0, "file", f"{t.source} [{t.part}]")
        frames.append(f)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True, sort=False)
    lead = [c for c in ["file", "date"] if c in df.columns]
    dims = [c for c in df.columns if c not in lead and c not in METRIC_LABELS]
    mets = [c for c in df.columns if c in METRIC_LABELS]
    return df[lead + dims + mets]


def analyse_channel(channel: str, tables: list[Table], images: list[dict], files: list[str], notes: list[str]) -> dict:
    cfg = CHANNELS[channel]
    totals = compute_totals(tables) if tables else {}
    derived = derive(channel, totals)
    ts = build_timeseries(tables)
    trend = trend_changes(ts)
    breakdowns = build_breakdowns(channel, tables)
    opps = opportunities_search(tables) if channel in ("gsc", "bing") else []
    insights = build_insights(channel, totals, derived, trend, breakdowns, opps)
    return {
        "key": channel, "label": cfg["label"], "color": cfg["color"],
        "files": files, "notes": notes,
        "totals": totals, "derived": derived,
        "kpis": kpi_cards(channel, totals, derived, trend),
        "funnel": build_funnel(channel, totals),
        "timeseries": ts, "trend": trend,
        "breakdowns": breakdowns, "opportunities": opps,
        "insights": insights, "images": images,
        "_tables": tables,
    }

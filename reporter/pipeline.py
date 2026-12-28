"""Orchestrates one reporting run: parse → analyse → AI → Excel → web report."""
from __future__ import annotations

import json
import re
import os
import shutil
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import ai, xlsx_images
from .analysis import analyse_channel, fmt_value
from .channels import CHANNEL_KEYWORDS, CHANNEL_ORDER, CHANNELS, METRIC_LABELS
from .parsers import IMAGE_EXT, TABLE_EXT, clean_table, parse_file
from .suggestions import rule_suggestions


def _image_tables(info: dict, src: str):
    tables = []
    rows = info.get("rows") or []
    if not rows and info.get("crops"):
        rows = [{"label": c["name"], "metrics": [{"name": k, "value": v} for k, v in c["metrics"].items()]} for c in info["crops"]]
    if rows:
        recs = [{"Ad / Item": r["label"], **{m["name"]: m["value"] for m in r["metrics"]}} for r in rows]
        t = clean_table(pd.DataFrame(recs), src, "screenshot table")
        if t:
            t.group = "screenshot|" + t.group
            tables.append(t)
    if info.get("overall_metrics"):
        t = clean_table(pd.DataFrame([{m["name"]: m["value"] for m in info["overall_metrics"]}]), src, "screenshot totals")
        if t:
            tables.append(t)
    return tables


def overview_of(results: dict) -> dict:
    rows = []
    for ch, r in results.items():
        t, d = r["totals"], r["derived"]
        top = next(((m, t[m]) for m in ("impressions", "sent", "users", "sessions", "posts") if t.get(m)), (None, None))
        resp = next(((m, t[m]) for m in ("clicks", "opens", "reads", "engaged_sessions", "pageviews") if t.get(m)), (None, None))
        outc = next(((m, t[m]) for m in ("conversions", "leads", "replies") if t.get(m)), (None, None))
        rate_key = next((m for m in ("conversion_rate", "ctr", "open_rate", "read_rate", "engagement_rate") if d.get(m)), None)
        rows.append({
            "channel": ch, "label": r["label"], "color": r["color"],
            "reach_metric": top[0], "reach": top[1],
            "response_metric": resp[0], "response": resp[1],
            "outcome_metric": outc[0], "outcome": outc[1],
            "spend": t.get("spend"), "revenue": t.get("revenue"),
            "key_rate_metric": rate_key, "key_rate": d.get(rate_key) if rate_key else None,
            "files": len(r["files"]), "images": len(r["images"]),
            "good": sum(1 for i in r["insights"] if i["severity"] == "good"),
            "issues": sum(1 for i in r["insights"] if i["severity"] in ("warning", "critical")),
        })
    # website analytics measure where every other channel sends people: its conversions overlap theirs,
    # so it neither competes for "best channel" nor adds to the total when other channels report outcomes
    site = {"ga4"}
    pool = [x for x in rows if x["outcome"] and x["channel"] not in site] or [x for x in rows if x["outcome"]]
    best = max(pool, key=lambda x: x["outcome"], default=None)
    tot_out = sum(x["outcome"] or 0 for x in pool)
    rpool = [x for x in rows if x["response"] and x["channel"] not in site] or [x for x in rows if x["response"]]
    tot_resp = sum(x["response"] or 0 for x in rpool)
    resp_label = " + ".join(dict.fromkeys(METRIC_LABELS[x["response_metric"]].lower() for x in rpool)) or "responses"
    out_label = " + ".join(dict.fromkeys(METRIC_LABELS[x["outcome_metric"]].lower() for x in pool)) or "outcomes"
    excluded = [x["label"] for x in rows if x["channel"] in site and (x["outcome"] or x["response"])
                and (len(pool) < len([y for y in rows if y["outcome"]]) or len(rpool) < len([y for y in rows if y["response"]]))]
    tot_spend = sum(x["spend"] or 0 for x in rows)
    parts = []
    for x in rows:
        bits = []
        if x["reach"]:
            bits.append(f"{fmt_value('impressions', x['reach'])} {METRIC_LABELS[x['reach_metric']].lower()}")
        if x["response"]:
            bits.append(f"{fmt_value('clicks', x['response'])} {METRIC_LABELS[x['response_metric']].lower()}")
        if x["outcome"]:
            bits.append(f"{fmt_value('conversions', x['outcome'])} {METRIC_LABELS[x['outcome_metric']].lower()}")
        if bits:
            parts.append(f"{x['label']}: " + ", ".join(bits))
    return {"rows": rows, "channel_count": len(rows), "best_channel": best["label"] if best else None,
            "total_outcomes": tot_out, "total_responses": tot_resp, "total_spend": tot_spend,
            "response_label": resp_label, "outcome_label": out_label, "site_excluded": excluded,
            "summary_text": ". ".join(parts) + "." if parts else "Not enough numeric data was found in the uploads."}


def ai_summary_payload(meta: dict, results: dict, overview: dict) -> dict:
    out = {"client": meta.get("client"), "period": meta.get("period"), "notes": meta.get("notes"), "channels": {}}
    for ch, r in results.items():
        out["channels"][r["label"]] = {
            "totals": r["totals"], "derived_rates": r["derived"],
            "benchmarks": CHANNELS[ch]["benchmarks"],
            "trend_second_half_vs_first": r["trend"],
            "funnel": [{k: f[k] for k in ("label", "value", "step_rate")} for f in r["funnel"]],
            "insights": [i["text"] for i in r["insights"]],
            "top_breakdowns": [{"by": b["label"], "rows": b["rows"][:10]} for b in r["breakdowns"][:3]],
            "seo_opportunities": r["opportunities"][:8],
            "screenshots": [{"file": im["file"], "summary": im.get("summary"), "creative_feedback": im.get("feedback"),
                             "ads": [{"name": c["name"], "metrics": c["metrics"], "feedback": c["feedback"]} for c in im.get("crops", [])]}
                            for im in r["images"]],
        }
    out["overview"] = overview["rows"]
    return out


def _channel_from_name(text: str) -> str | None:
    t = re.sub(r"[_\-.]+", " ", str(text)).lower()
    for ch, pat in CHANNEL_KEYWORDS:
        if re.search(pat, t):
            return ch
    return None


def route_tables(file_name: str, tables: list, uploaded_as: str) -> dict:
    """Send each sheet of a multi-channel workbook to its channel.
    Files in the general section are routed by sheet name, then file name. Files put in a channel's own section stay
    there unless the workbook has sheets named for two or more different channels."""
    file_ch = _channel_from_name(Path(file_name).stem)
    sheet_ch = {t.sheet: _channel_from_name(t.sheet) for t in tables}
    multi = len({c for c in sheet_ch.values() if c}) >= 2
    out = {}
    for t in tables:
        if uploaded_as == "other":
            target = sheet_ch.get(t.sheet) or file_ch or "other"
        elif multi and sheet_ch.get(t.sheet):
            target = sheet_ch[t.sheet]
        else:
            target = uploaded_as
        out.setdefault(target, []).append(t)
    return out


def dedupe_tables(tables: list) -> tuple[list, list]:
    """The same table uploaded twice (e.g. GA4 in its own export and again in a combined workbook) is counted once.
    Tables match when they partition the data the same way and every metric value is identical."""
    seen, keep, dupes = set(), [], []
    for t in tables:
        mets = sorted(m for m in t.metric_map if m in t.clean.columns)
        if not mets:
            keep.append(t)
            continue
        vals = t.clean[mets].apply(lambda col: col.round(4)).fillna(-1)
        key = (t.kind, t.group.replace("item", ""), tuple(mets), tuple(sorted(map(tuple, vals.values.tolist()))))
        if key in seen:
            dupes.append(f"{t.source} [{t.part}]")
            continue
        seen.add(key)
        keep.append(t)
    return keep, dupes


def run(run_dir: Path, meta: dict, progress=lambda pct, msg: None) -> dict:
    run_dir = Path(run_dir)
    up, outdir = run_dir / "uploads", run_dir / "output"
    if outdir.exists():
        shutil.rmtree(outdir)
    (outdir / "assets").mkdir(parents=True)
    from . import analysis as _an
    _an.CURRENCY = meta.get("currency") or "₹"
    use_ai = meta.get("use_ai", True) and ai.available()
    progress(3, "Claude connected – AI analysis on" if use_ai else "Running without Claude (rule-based analysis)")

    uploaded = [c for c in CHANNEL_ORDER if (up / c).exists() and any((up / c).iterdir())]
    bucket = {}   # channel -> {"tables", "notes", "files", "images"}

    def B(ch):
        return bucket.setdefault(ch, {"tables": [], "notes": [], "files": [], "images": []})

    for ci, ch in enumerate(uploaded):
        label = CHANNELS[ch]["label"]
        base = 5 + 50 * ci / max(1, len(uploaded))
        progress(base, f"Reading {label} files")
        for f in sorted((up / ch).rglob("*")):
            if not f.is_file():
                continue
            ext = f.suffix.lower()
            if ext in IMAGE_EXT:
                B(ch)["files"].append(f.name)
                asset = outdir / "assets" / ch / f.name
                asset.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, asset)
                entry = {"file": f.name, "path": str(asset), "role": "creative" if "creative" in f.parent.name else "screenshot",
                         "summary": None, "feedback": None, "crops": [], "kind": None}
                if use_ai:
                    progress(base + 2, f"Reading screenshot {f.name} with Claude")
                    try:
                        info = ai.analyse_image(f, label, outdir / "assets" / ch / "ads")
                    except Exception as e:  # noqa: BLE001
                        info = {}
                        B(ch)["notes"].append(f"{f.name}: screenshot analysis failed ({e})")
                    if info:
                        entry.update(kind=info.get("kind"), summary=info.get("summary"), feedback=info.get("creative_feedback"),
                                     crops=info.get("crops", []))
                        B(ch)["tables"] += _image_tables(info, f"{f.name} (screenshot)")
                    elif ai.last_error:
                        B(ch)["notes"].append(f"{f.name}: Claude could not read it ({ai.last_error})")
                B(ch)["images"].append(entry)
            elif ext in TABLE_EXT:
                t, n = parse_file(f.name, f.read_bytes(), ai.map_columns if use_ai else None)
                routes = route_tables(f.name, t, ch)
                if ext in (".xlsx", ".xlsm"):
                    # pictures placed in the sheet (e.g. a "Creative" column): each one next to its ad's row
                    sheet_target = {x.sheet: tg for tg, tabs in routes.items() for x in tabs}
                    file_target = (_channel_from_name(Path(f.name).stem) if ch == "other" else ch) or ch
                    found, img_notes = xlsx_images.extract(f, outdir / "assets" / "_embedded", f.name)
                    for e in found:
                        tg = sheet_target.get(e["sheet"]) or file_target
                        for c in e["crops"]:
                            dst = outdir / "assets" / tg / "creatives" / Path(c["path"]).name
                            dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.move(c["path"], dst)
                            c["path"] = str(dst)
                        B(tg)["images"].append({"file": e["file"], "path": None, "role": "creative", "kind": "embedded",
                                                "summary": f"{len(e['crops'])} creatives placed in this sheet",
                                                "feedback": None, "crops": e["crops"]})
                        B(tg)["notes"] += [x for x in img_notes if f"[{e['sheet']}]" in x]
                for target, tabs in routes.items():
                    B(target)["tables"] += tabs
                    sheets = sorted({x.sheet for x in tabs if x.sheet})
                    B(target)["files"].append(f.name if len(routes) == 1 else f"{f.name} › {', '.join(sheets)}")
                    if target != ch:
                        B(target)["notes"].append(f"{f.name}: {', '.join(repr(s_) for s_ in sheets) or 'file'} "
                                                  f"analysed under {CHANNELS[target]['label']} (detected from its name)")
                if not routes:
                    B(ch)["files"].append(f.name)
                # notes follow the tables they describe
                for note in n:
                    tgt = next((tg for tg, tabs in routes.items() if any(x.part.split(" › ")[0] in note for x in tabs)), ch)
                    B(tgt)["notes"].append(note)
            else:
                B(ch)["files"].append(f.name)
                B(ch)["notes"].append(f"{f.name}: unsupported file type, skipped")

    results = {}
    order = [c for c in CHANNEL_ORDER if c in bucket]
    for ci, ch in enumerate(order):
        b = bucket[ch]
        tables, dupes = dedupe_tables(b["tables"])
        b["notes"] += [f"{d}: same numbers as another uploaded table – counted once" for d in dupes]
        if not tables and not b["images"] and ch == "other" and not any("could not read" in n or "unsupported" in n for n in b["notes"]):
            continue   # everything in the general upload was routed to its own channel
        progress(55 + 5 * ci / max(1, len(order)), f"Analysing {CHANNELS[ch]['label']}")
        results[ch] = analyse_channel(ch, tables, b["images"], b["files"], b["notes"])

    if not results:
        raise ValueError("No files were uploaded.")

    overview = overview_of(results)
    progress(62, "Writing expert recommendations")
    rec = None
    if use_ai:
        try:
            rec = ai.expert_suggestions(ai_summary_payload(meta, results, overview))
        except Exception:  # noqa: BLE001
            rec = None
    if not rec:
        rec = rule_suggestions(results, overview)

    from .excel import write_channel_workbook, write_consolidated_workbook
    from .webreport import write_web_report
    outputs = []
    for i, (ch, r) in enumerate(results.items()):
        progress(66 + 18 * i / len(results), f"Building {r['label']} Excel report")
        p = outdir / (re.sub(r"[^A-Za-z0-9]+", "_", r["label"]).strip("_") + "_Report.xlsx")
        write_channel_workbook(p, r, meta)
        outputs.append({"type": "excel", "channel": ch, "label": f"{r['label']} report", "file": p.name})
    progress(86, "Building consolidated Excel report")
    p = outdir / "Consolidated_Marketing_Report.xlsx"
    write_consolidated_workbook(p, results, overview, rec, meta)
    outputs.insert(0, {"type": "excel", "channel": "all", "label": "Consolidated report", "file": p.name})
    progress(93, "Building interactive web report")
    p = outdir / "Consolidated_Report.html"
    write_web_report(p, results, overview, rec, meta)
    outputs.insert(0, {"type": "html", "channel": "all", "label": "Interactive web report", "file": p.name})

    manifest = {"meta": meta, "created": datetime.now().isoformat(timespec="seconds"), "ai_used": use_ai,
                "ai_error": None if use_ai else ai.last_error, "outputs": outputs,
                "recommendations": rec, "overview": overview,
                "notes": {r["label"]: r["notes"] for r in results.values() if r["notes"]}}
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    progress(100, "Done")
    return manifest


def write_status(status_path: Path, data: dict):
    """Atomic write so a reader never sees a half-written file."""
    tmp = status_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, default=str), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(tmp, status_path)
            return
        except PermissionError:      # Windows: reader has the file open for a moment
            time.sleep(0.05)


def safe_run(run_dir: Path, meta: dict, status_path: Path):
    def progress(pct, msg):
        write_status(status_path, {"state": "running", "pct": round(pct), "message": msg})
    try:
        m = run(run_dir, meta, progress)
        write_status(status_path, {"state": "done", "pct": 100, "message": "Done", "manifest": m})
    except Exception as e:  # noqa: BLE001
        write_status(status_path, {"state": "error", "pct": 100, "message": str(e), "trace": traceback.format_exc()})

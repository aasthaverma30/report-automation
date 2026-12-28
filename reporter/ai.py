"""Claude-powered helpers: screenshot reading + ad cropping, messy-column mapping, expert suggestions.

Everything here is optional. If no Claude credentials are available the app still
works: images are shown as-is and suggestions come from the rule engine.
Credentials: `ant auth login` or the ANTHROPIC_API_KEY environment variable.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
from pathlib import Path

from PIL import Image

MODEL = os.environ.get("REPORT_MODEL", "claude-opus-5-6")
# Claude 4.7+ high-resolution vision tier
MAX_EDGE, MAX_TOKENS = 2576, 4784

_client = None
_available: bool | None = None
last_error: str | None = None


def _get_client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(max_retries=2, timeout=300)
    return _client


def available() -> bool:
    """True when a Claude credential works. Cached after the first check."""
    global _available, last_error
    if os.environ.get("REPORT_DISABLE_AI") == "1":
        return False
    if _available is None:
        try:
            _get_client().models.retrieve(MODEL)
            _available = True
        except Exception as e:  # noqa: BLE001
            last_error = f"{type(e).__name__}: {e}"
            _available = False
    return _available


def _call_json(content, schema: dict, system: str, max_tokens: int = 16000, effort: str = "medium") -> dict | None:
    """One structured-output request. Retries once on schema_enforcement_failed."""
    import anthropic
    global last_error
    client = _get_client()
    params = dict(model=MODEL, max_tokens=max_tokens, system=system,
                  messages=[{"role": "user", "content": content}],
                  output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
    for attempt in range(2):
        try:
            try:
                # server-side refusal fallback (routes a declined request to another model)
                resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
            except (TypeError, anthropic.BadRequestError):
                resp = client.messages.create(**params)
        except anthropic.APIConnectionError as e:
            last_error = f"connection: {e}"
            return None
        except anthropic.APIStatusError as e:
            last_error = f"API {e.status_code}: {e.message}"
            return None
        if resp.stop_reason == "schema_enforcement_failed" and attempt == 0:
            continue
        if resp.stop_reason not in ("end_turn", "stop_sequence"):
            last_error = f"stop_reason={resp.stop_reason}"
            return None
        text = next((b.text for b in reversed(resp.content) if getattr(b, "type", "") == "text"), None)
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            last_error = "invalid JSON"
            return None
    return None


# ------------------------------------------------------------------ images

def resized_size(width, height, max_edge=MAX_EDGE, max_tokens=MAX_TOKENS):
    def fits(w, h):
        return (math.ceil(w / 28) * 28 <= max_edge and math.ceil(h / 28) * 28 <= max_edge
                and math.ceil(w / 28) * math.ceil(h / 28) <= max_tokens)
    if fits(width, height):
        return width, height
    if height > width:
        h, w = resized_size(height, width, max_edge, max_tokens)
        return w, h
    aspect = width / height
    lo, hi = 1, width
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if fits(mid, max(round(mid / aspect), 1)):
            lo = mid
        else:
            hi = mid
    return lo, max(round(lo / aspect), 1)


_METRIC_ITEM = {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "number"}},
                "required": ["name", "value"], "additionalProperties": False}
_BOX = {"type": "object", "properties": {k: {"type": "integer"} for k in ("x0", "y0", "x1", "y1")},
        "required": ["x0", "y0", "x1", "y1"], "additionalProperties": False}
IMAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["ads_dashboard", "single_creative", "metrics_table", "analytics_chart", "other"]},
        "summary": {"type": "string"},
        "overall_metrics": {"type": "array", "items": _METRIC_ITEM},
        "rows": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "metrics": {"type": "array", "items": _METRIC_ITEM}},
            "required": ["label", "metrics"], "additionalProperties": False}},
        "ads": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"},
            "box": _BOX,
            "metrics": {"type": "array", "items": _METRIC_ITEM},
            "creative_feedback": {"type": "string"}},
            "required": ["name", "box", "metrics", "creative_feedback"], "additionalProperties": False}},
        "creative_feedback": {"type": "string"},
    },
    "required": ["kind", "summary", "overall_metrics", "rows", "ads", "creative_feedback"],
    "additionalProperties": False,
}

IMAGE_SYSTEM = """You are a senior performance-marketing analyst reading screenshots from marketing tools
(LinkedIn Campaign Manager, Meta Ads, email/WhatsApp platforms, GA4, Search Console, Bing).
Return only what is visible. Metric names use these canonical keys when they apply:
impressions, reach, clicks, ctr, spend, cpc, cpm, leads, cpl, conversions, engagements, reactions,
comments, shares, followers, sent, delivered, opens, open_rate, reads, replies, sessions, users, revenue.
Numbers: plain numbers (1.2K -> 1200, 12.5% -> 0.125, currency symbols dropped).
"""


def _image_prompt(w, h, channel):
    return f"""This screenshot was uploaded to the **{channel}** section of a marketing report. It is {w}x{h} pixels.

1. Classify it (kind).
2. `overall_metrics`: account/campaign totals that are visible.
3. `rows`: one entry per row of any visible metrics table (campaign, ad set, ad, post, query...).
4. `ads`: if the image shows ad creatives / ad previews (e.g. an ads dashboard with several ad thumbnails or
   previews), return EVERY distinct ad creative with a tight bounding box around that ad's visual
   (image/video thumbnail plus its headline/intro text if attached), in absolute pixel coordinates of
   this {w}x{h} image (x0,y0 top-left; x1,y1 bottom-right). Attach the metrics shown for that ad, and a
   one-sentence creative critique (hook, copy, visual, CTA). If the whole image is one creative, return one
   ad covering it. If there are no creatives, return an empty list.
5. `creative_feedback`: overall notes on creative quality, or "" if not applicable.
6. `summary`: 1-2 sentences on what this screenshot shows."""


def analyse_image(path: Path, channel_label: str, crops_dir: Path) -> dict:
    """Read a screenshot: metrics, table rows, and a cropped image per ad."""
    img = Image.open(path)
    img.load()
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    W, H = img.size
    w, h = resized_size(W, H)
    send = img if (w, h) == (W, H) else img.resize((w, h), Image.LANCZOS)
    buf = io.BytesIO()
    send.save(buf, format="PNG")
    b64 = base64.standard_b64encode(buf.getvalue()).decode()
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
        {"type": "text", "text": _image_prompt(w, h, channel_label)},
    ]
    data = _call_json(content, IMAGE_SCHEMA, IMAGE_SYSTEM, max_tokens=16000, effort="medium")
    if not data:
        return {}
    sx, sy = W / w, H / h
    crops = []
    crops_dir.mkdir(parents=True, exist_ok=True)
    for i, ad in enumerate(data.get("ads", [])):
        b = ad["box"]
        x0, x1 = sorted((max(0, min(w, b["x0"])), max(0, min(w, b["x1"]))))
        y0, y1 = sorted((max(0, min(h, b["y0"])), max(0, min(h, b["y1"]))))
        if (x1 - x0) < 24 or (y1 - y0) < 24:
            continue
        pad = 6
        box = (max(0, int(x0 * sx) - pad), max(0, int(y0 * sy) - pad), min(W, int(x1 * sx) + pad), min(H, int(y1 * sy) + pad))
        crop = img.crop(box)
        out = crops_dir / f"{path.stem}_ad{i + 1}.png"
        crop.save(out)
        crops.append({"name": ad["name"] or f"Ad {i + 1}", "path": str(out), "box": list(box),
                      "metrics": {m["name"]: m["value"] for m in ad["metrics"]},
                      "feedback": ad["creative_feedback"]})
    data["crops"] = crops
    return data


# ------------------------------------------------------------------ messy columns

def map_columns(columns: list[str], sample: list[list]) -> dict:
    from .channels import DIMENSION_SYNONYMS, METRIC_SYNONYMS
    keys = sorted(METRIC_SYNONYMS) + sorted(DIMENSION_SYNONYMS) + ["date", "ignore"]
    schema = {"type": "object", "properties": {"mapping": {"type": "array", "items": {"type": "object", "properties": {
        "column": {"type": "string"}, "canonical": {"type": "string", "enum": keys}},
        "required": ["column", "canonical"], "additionalProperties": False}}},
        "required": ["mapping"], "additionalProperties": False}
    text = ("Map each column of this marketing export to a canonical key (or 'ignore').\n"
            f"Columns: {json.dumps(columns)}\nFirst rows: {json.dumps(sample)[:4000]}")
    data = _call_json([{"type": "text", "text": text}], schema,
                      "You map messy spreadsheet headers from marketing tools to canonical metric keys.",
                      max_tokens=4000, effort="low")
    if not data:
        return {}
    return {m["column"]: m["canonical"] for m in data["mapping"] if m["canonical"] != "ignore"}


# ------------------------------------------------------------------ suggestions

SUGGESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "executive_summary": {"type": "string"},
        "suggestions": {"type": "array", "items": {"type": "object", "properties": {
            "title": {"type": "string"},
            "channel": {"type": "string"},
            "priority": {"type": "string", "enum": ["High", "Medium", "Low"]},
            "evidence": {"type": "string"},
            "actions": {"type": "array", "items": {"type": "string"}},
            "expected_impact": {"type": "string"},
            "effort": {"type": "string", "enum": ["Quick win", "Medium", "Project"]}},
            "required": ["title", "channel", "priority", "evidence", "actions", "expected_impact", "effort"],
            "additionalProperties": False}},
    },
    "required": ["headline", "executive_summary", "suggestions"],
    "additionalProperties": False,
}

SUGGESTION_SYSTEM = """You are a senior growth-marketing consultant (15+ years across B2B and B2C, email,
WhatsApp, LinkedIn Ads, SEO and analytics). You review a client's consolidated channel data and give the
5 highest-leverage recommendations. Every recommendation must cite specific numbers from the data as
evidence, give 2-4 concrete actions someone can start this week, and an honest expected impact.
Order by impact. Cover the channels with the biggest gaps rather than spreading evenly. Don't invent data
that isn't in the summary; if the data is thin, say what to measure next."""


def expert_suggestions(summary: dict) -> dict | None:
    text = ("Here is the consolidated marketing report data (JSON). Write a punchy headline, a 3-4 sentence "
            "executive summary, and exactly 5 suggestions.\n\n" + json.dumps(summary, default=str)[:150000])
    data = _call_json([{"type": "text", "text": text}], SUGGESTION_SCHEMA, SUGGESTION_SYSTEM,
                      max_tokens=16000, effort="high")
    if data and len(data.get("suggestions", [])) >= 5:
        data["suggestions"] = data["suggestions"][:5]
        data["source"] = "ai"
        return data
    return None

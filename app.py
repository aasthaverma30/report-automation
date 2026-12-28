"""Report Automation – local web app.

Run:  uv run python app.py        then open http://localhost:8787  (port: REPORT_PORT env var)
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from reporter import ai
from reporter.channels import CHANNELS, CHANNEL_ORDER
from reporter.pipeline import safe_run

ROOT = Path(__file__).parent
RUNS = ROOT / "runs"
RUNS.mkdir(exist_ok=True)
app = FastAPI(title="Report Automation")


def _safe(name: str) -> str:
    name = Path(name).name
    return re.sub(r"[^A-Za-z0-9._ \-()]+", "_", name)[:150] or "file"


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/api/config")
def config():
    return {"channels": [{"key": k, "label": CHANNELS[k]["label"], "color": CHANNELS[k]["color"], "hint": CHANNELS[k]["hint"]} for k in CHANNEL_ORDER],
            "ai": ai.available(), "ai_error": ai.last_error, "model": ai.MODEL}


@app.post("/api/runs")
async def create_run(request: Request):
    form = await request.form()
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    run_dir = RUNS / run_id
    count = 0
    for field, value in form.multi_items():
        if not hasattr(value, "filename") or not value.filename:
            continue
        ch, _, sub = field.partition(":")
        if ch not in CHANNELS:
            continue
        d = run_dir / "uploads" / ch / ("creatives" if sub == "creatives" else "")
        d.mkdir(parents=True, exist_ok=True)
        (d / _safe(value.filename)).write_bytes(await value.read())
        count += 1
    if not count:
        raise HTTPException(400, "Upload at least one file.")
    meta = {"client": str(form.get("client") or "").strip(), "period": str(form.get("period") or "").strip(),
            "currency": str(form.get("currency") or "₹"), "notes": str(form.get("notes") or "").strip(),
            "use_ai": str(form.get("use_ai") or "1") == "1"}
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    status = run_dir / "status.json"
    status.write_text(json.dumps({"state": "queued", "pct": 0, "message": "Queued"}), encoding="utf-8")
    threading.Thread(target=safe_run, args=(run_dir, meta, status), daemon=True).start()
    return {"id": run_id, "files": count}


@app.get("/api/runs")
def list_runs():
    """Every run that has a status or a finished report (runs made from the command line have only the manifest)."""
    out = []
    for d in RUNS.iterdir():
        if not d.is_dir() or (d / ".hidden").exists():   # developer test runs are marked hidden
            continue
        st, man = d / "status.json", d / "output" / "manifest.json"
        s = {}
        if st.exists():
            try:
                s = json.loads(st.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, PermissionError):
                continue
        manifest = s.get("manifest")
        if manifest is None and man.exists() and s.get("state") in (None, "done"):
            try:
                manifest = json.loads(man.read_text(encoding="utf-8"))
                s.setdefault("state", "done")
            except (json.JSONDecodeError, PermissionError):
                manifest = None
        if not s:
            continue
        manifest = manifest or {}
        meta = manifest.get("meta") or {}
        if (d / "meta.json").exists():
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        created = manifest.get("created") or datetime.fromtimestamp(d.stat().st_mtime).isoformat(timespec="seconds")
        outputs = [o for o in manifest.get("outputs", []) if (d / "output" / o["file"]).exists()]
        out.append({"id": d.name, "state": s.get("state"), "message": s.get("message"), "client": meta.get("client"),
                    "period": meta.get("period"), "created": created, "outputs": outputs,
                    "channels": [r.get("label") for r in (manifest.get("overview") or {}).get("rows", [])],
                    "headline": (manifest.get("recommendations") or {}).get("headline")})
    out.sort(key=lambda r: r["created"], reverse=True)
    return out[:50]


@app.get("/runs/{run_id}/all-excel.zip")
def download_all_excel(run_id: str):
    import io
    import zipfile
    from fastapi.responses import Response
    outdir = RUNS / _safe(run_id) / "output"
    files = sorted(outdir.glob("*.xlsx")) if outdir.exists() else []
    if not files:
        raise HTTPException(404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
        html = outdir / "Consolidated_Report.html"
        if html.exists():
            z.write(html, html.name)
    name = f"marketing-reports-{_safe(run_id)}.zip"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/runs/{run_id}")
def run_status(run_id: str):
    st = RUNS / _safe(run_id) / "status.json"
    if not st.exists():
        raise HTTPException(404)
    for _ in range(10):
        try:
            return JSONResponse(json.loads(st.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, PermissionError):
            time.sleep(0.05)
    return JSONResponse({"state": "running", "pct": 0, "message": "Working…"})


@app.get("/runs/{run_id}/{filename}")
def get_output(run_id: str, filename: str, download: int = 0):
    p = RUNS / _safe(run_id) / "output" / _safe(filename)
    if not p.exists():
        raise HTTPException(404)
    if p.suffix == ".html" and not download:
        return FileResponse(p, media_type="text/html")
    return FileResponse(p, filename=p.name)


if __name__ == "__main__":
    import os
    port = int(os.environ.get("REPORT_PORT", "8787"))
    print(f"Report Automation running at http://localhost:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port)

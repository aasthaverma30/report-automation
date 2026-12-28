"""Report Automation – web app. Runs on your PC or on Vercel.

On your PC:  uv run python app.py        then open http://localhost:8787  (port: REPORT_PORT env var)
             Files and reports are kept in the local runs/ folder. No password unless APP_PASSWORD is set.
On Vercel:   needs APP_PASSWORD and a private Blob store with BLOB_READ_WRITE_TOKEN (see README).
             Files go from the browser straight into Blob; each report is built inside one request.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import queue
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Body, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from reporter import ai, pipeline
from reporter.channels import CHANNELS, CHANNEL_ORDER
from reporter.storage import LocalStore, content_type, get_store

ROOT = Path(__file__).parent
store = get_store()
ON_VERCEL = bool(os.environ.get("VERCEL"))
PASSWORD = os.environ.get("APP_PASSWORD", "")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "50"))
COOKIE = "ra_session"
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
app = FastAPI(title="Report Automation")


def _safe(name: str) -> str:
    name = Path(name).name
    return re.sub(r"[^A-Za-z0-9._ \-()]+", "_", name)[:150] or "file"


def _run_id(run_id: str) -> str:
    if not RUN_ID.fullmatch(run_id):
        raise HTTPException(404)
    return run_id


# ------------------------------------------------------------------ password
def _session_value() -> str:
    return hmac.new(PASSWORD.encode(), b"report-automation-session-v1", hashlib.sha256).hexdigest()


def _setup_problem() -> str | None:
    if not ON_VERCEL:
        return None
    if not PASSWORD:
        return "Set an <b>APP_PASSWORD</b> environment variable in the Vercel project, then redeploy. The app stays locked until then, because reports contain client data."
    if store.kind != "blob":
        return "Connect a <b>private Blob store</b> to this project with a read-write token (<code>BLOB_READ_WRITE_TOKEN</code>), then redeploy. Without it, uploads and reports would be lost."
    return None


@app.middleware("http")
async def guard(request: Request, call_next):
    problem = _setup_problem()
    if problem:
        return HTMLResponse(_page("Setup needed", f"<p>{problem}</p>"), status_code=503)
    if PASSWORD and request.url.path != "/login":
        if not hmac.compare_digest(request.cookies.get(COOKIE, ""), _session_value()):
            if request.url.path.startswith("/api/"):
                return JSONResponse({"detail": "Not signed in"}, status_code=401)
            return RedirectResponse("/login", status_code=303)
    return await call_next(request)


def _page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} – Report Automation</title><style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;font-family:Inter,"Segoe UI",system-ui,sans-serif;background:linear-gradient(135deg,#0b2c5c,#0e3d7e 55%,#1757ac);color:#191919}}
.box{{background:#fff;border-radius:14px;padding:32px 34px;width:min(380px,90vw);box-shadow:0 10px 40px rgba(0,0,0,.25)}}
h1{{margin:0 0 6px;font-size:22px}} p{{color:#555;line-height:1.5;font-size:14px}}
input{{width:100%;box-sizing:border-box;padding:11px 12px;border:1px solid #ccd;border-radius:9px;font:inherit;margin:8px 0 14px}}
button{{width:100%;padding:11px;border:0;border-radius:9px;background:#1b64be;color:#fff;font:600 15px inherit;cursor:pointer}}
.err{{color:#c62828;font-size:13px;margin:0 0 8px}}</style></head><body><div class="box"><h1>{title}</h1>{body}</div></body></html>"""


@app.get("/login", response_class=HTMLResponse)
def login_page(error: str = ""):
    msg = '<p class="err">Wrong password. Try again.</p>' if error else ""
    return _page("Marketing reports", f"""<p>Enter the password to open the report app.</p>{msg}
<form method="post" action="/login"><input type="password" name="password" autofocus autocomplete="current-password" aria-label="Password" placeholder="Password">
<button type="submit">Sign in</button></form>""")


@app.post("/login")
def login(password: str = Form("")):
    if not PASSWORD:
        return RedirectResponse("/", status_code=303)
    if not hmac.compare_digest(password.encode(), PASSWORD.encode()):
        time.sleep(1)                      # slow down guessing
        return RedirectResponse("/login?error=1", status_code=303)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(COOKIE, _session_value(), max_age=30 * 86400, httponly=True, samesite="lax", secure=ON_VERCEL)
    return r


@app.get("/logout")
def logout():
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie(COOKIE)
    return r


# ------------------------------------------------------------------ pages & config
@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/static/blob-client.js")
def blob_client_js():
    return Response((ROOT / "static" / "blob-client.js").read_bytes(), media_type="text/javascript",
                    headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/config")
def config():
    return {"channels": [{"key": k, "label": CHANNELS[k]["label"], "color": CHANNELS[k]["color"], "hint": CHANNELS[k]["hint"]} for k in CHANNEL_ORDER],
            "ai": ai.available(), "ai_error": ai.last_error, "model": ai.MODEL,
            "upload": store.kind, "max_mb": MAX_UPLOAD_MB, "signed_in": bool(PASSWORD)}


# ------------------------------------------------------------------ create a run, then upload its files
@app.post("/api/runs")
def create_run(body: dict = Body(...)):
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    meta = {"client": str(body.get("client") or "").strip()[:120], "period": str(body.get("period") or "").strip()[:120],
            "currency": str(body.get("currency") or "₹")[:6], "notes": str(body.get("notes") or "").strip()[:4000],
            "use_ai": bool(body.get("use_ai", True)), "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    store.put(f"runs/{run_id}/meta.json", json.dumps(meta, indent=2, ensure_ascii=False).encode())
    return {"id": run_id, "upload": store.kind}


def _upload_key(channel: str, sub: str, filename: str) -> str:
    if channel not in CHANNELS or sub not in ("", "creatives"):
        raise HTTPException(400, "Unknown upload section.")
    return f"{channel}/{sub + '/' if sub else ''}{_safe(filename)}"


@app.post("/api/runs/{run_id}/files")
async def upload_file(run_id: str, request: Request):
    """Local mode: one file per request into runs/<id>/uploads/."""
    run_id = _run_id(run_id)
    if store.kind != "local":
        raise HTTPException(404)
    if store.get(f"runs/{run_id}/meta.json") is None:
        raise HTTPException(404, "Unknown run.")
    form = await request.form()
    n = 0
    for field, value in form.multi_items():
        if hasattr(value, "filename") and value.filename:
            ch, _, sub = field.partition(":")
            store.put(f"runs/{run_id}/uploads/{_upload_key(ch, sub, value.filename)}", await value.read())
            n += 1
    if not n:
        raise HTTPException(400, "No file in the request.")
    return {"ok": True, "files": n}


UPLOAD_PATH = re.compile(r"runs/([A-Za-z0-9_-]{1,64})/uploads/([a-z0-9_]+)(?:/(creatives))?/([^/]{1,150})")


@app.post("/api/blob-token")
def blob_token(body: dict = Body(...)):
    """Vercel mode: signs one direct browser→Blob upload (the protocol @vercel/blob/client's upload() speaks)."""
    if store.kind != "blob":
        raise HTTPException(404)
    if body.get("type") != "blob.generate-client-token":
        raise HTTPException(400, "Unsupported event.")
    pathname = str((body.get("payload") or {}).get("pathname") or "")
    m = UPLOAD_PATH.fullmatch(pathname)
    if not m or m[2] not in CHANNELS:
        raise HTTPException(400, "Upload path not allowed.")
    raw = store.get(f"runs/{m[1]}/meta.json")
    if raw is None:
        raise HTTPException(400, "Unknown run.")
    created = datetime.fromisoformat(json.loads(raw)["created"])
    if datetime.now(timezone.utc) - created > timedelta(hours=3):
        raise HTTPException(400, "This run is closed for uploads. Start a new one.")
    return {"type": "blob.generate-client-token",
            "clientToken": store.client_token(pathname, MAX_UPLOAD_MB * 1024 * 1024)}


# ------------------------------------------------------------------ build the reports (inside this request)
def _summary(run_id: str, meta: dict, state: str, message: str, manifest: dict | None = None) -> dict:
    manifest = manifest or {}
    return {"id": run_id, "state": state, "message": message, "client": meta.get("client"), "period": meta.get("period"),
            "created": manifest.get("created") or meta.get("created") or datetime.now().isoformat(timespec="seconds"),
            "outputs": manifest.get("outputs", []),
            "channels": [r.get("label") for r in (manifest.get("overview") or {}).get("rows", [])],
            "headline": (manifest.get("recommendations") or {}).get("headline")}


def _put_summary(s: dict):
    store.put(f"runs/{s['id']}/summary.json", json.dumps(s, default=str, ensure_ascii=False).encode())


def _build(run_id: str, meta: dict, emit):
    prefix = f"runs/{run_id}/uploads/"
    if isinstance(store, LocalStore):
        run_dir, tmp = ROOT / "runs" / run_id, None
    else:
        tmp = tempfile.mkdtemp(prefix="run-")
        run_dir = Path(tmp)
        keys = store.list(prefix)
        for i, key in enumerate(keys):
            rel = key[len(prefix):].split("/")
            dest = run_dir / "uploads" / Path(*rel[:-1]) / _safe(rel[-1])
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(store.get(key) or b"")
            emit(2 + 8 * (i + 1) / max(len(keys), 1), f"Reading uploaded files ({i + 1}/{len(keys)})")
    try:
        if not (run_dir / "uploads").exists() or not any(p.is_file() for p in (run_dir / "uploads").rglob("*")):
            raise ValueError("No files were uploaded for this run.")
        manifest = pipeline.run(run_dir, meta, lambda pct, msg: emit(10 + pct * 0.82, msg))
        if tmp:
            outs = [f for f in (run_dir / "output").iterdir() if f.is_file()]
            for i, f in enumerate(outs):
                store.put(f"runs/{run_id}/output/{f.name}", f.read_bytes())
                emit(92 + 7 * (i + 1) / len(outs), f"Saving {f.name}")
        return manifest
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


@app.post("/api/runs/{run_id}/process")
def process_run(run_id: str):
    """Streams progress as JSON lines while the reports are built; the last line has the result."""
    run_id = _run_id(run_id)
    raw = store.get(f"runs/{run_id}/meta.json")
    if raw is None:
        raise HTTPException(404, "Unknown run.")
    meta = json.loads(raw)
    q: queue.Queue = queue.Queue()

    def work():
        try:
            _put_summary(_summary(run_id, meta, "running", "Building reports…"))
            manifest = _build(run_id, meta, lambda pct, msg: q.put({"pct": round(pct), "message": msg}))
            _put_summary(_summary(run_id, meta, "done", "Done", manifest))
            q.put({"state": "done", "pct": 100, "manifest": manifest})
        except Exception as e:  # noqa: BLE001
            try:
                _put_summary(_summary(run_id, meta, "error", str(e)))
            except Exception:  # noqa: BLE001
                pass
            q.put({"state": "error", "message": str(e)})
        finally:
            q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def lines():
        while True:
            try:
                item = q.get(timeout=8)
            except queue.Empty:
                yield b"\n"                      # keeps the connection alive during long steps
                continue
            if item is None:
                return
            yield (json.dumps(item, default=str, ensure_ascii=False) + "\n").encode()

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ your reports
def _legacy_summary(run_id: str) -> dict | None:
    """Runs made before summary.json existed (local only): rebuild the entry from status/manifest."""
    d = ROOT / "runs" / run_id
    s = {}
    if (d / "status.json").exists():
        try:
            s = json.loads((d / "status.json").read_text(encoding="utf-8"))
        except (json.JSONDecodeError, PermissionError):
            return None
    manifest = s.get("manifest")
    man = d / "output" / "manifest.json"
    if manifest is None and man.exists() and s.get("state") in (None, "done"):
        try:
            manifest = json.loads(man.read_text(encoding="utf-8"))
            s.setdefault("state", "done")
        except (json.JSONDecodeError, PermissionError):
            manifest = None
    if not s:
        return None
    meta = (manifest or {}).get("meta") or {}
    if (d / "meta.json").exists():
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    out = _summary(run_id, meta, s.get("state"), s.get("message"), manifest)
    if not (manifest or {}).get("created"):
        out["created"] = datetime.fromtimestamp(d.stat().st_mtime).isoformat(timespec="seconds")
    return out


@app.get("/api/runs")
def list_runs():
    keys = store.list("runs/")
    ids, hidden, summaries = set(), set(), set()
    for k in keys:
        parts = k.split("/")
        if len(parts) < 3:
            continue
        ids.add(parts[1])
        if parts[2] == ".hidden":
            hidden.add(parts[1])                 # developer test runs
        elif parts[2] == "summary.json":
            summaries.add(parts[1])

    def load(run_id):
        if run_id in summaries:
            raw = store.get(f"runs/{run_id}/summary.json")
            s = json.loads(raw) if raw else None
        elif isinstance(store, LocalStore):
            s = _legacy_summary(run_id)
        else:
            s = None
        if s and s.get("state") == "done":
            have = {k.rsplit("/", 1)[-1] for k in keys if k.startswith(f"runs/{run_id}/output/")}
            s["outputs"] = [o for o in s.get("outputs", []) if o["file"] in have]
        return s

    with ThreadPoolExecutor(8) as pool:
        out = [s for s in pool.map(load, sorted(ids - hidden)) if s]
    out.sort(key=lambda r: str(r.get("created") or ""), reverse=True)
    return out[:50]


@app.get("/runs/{run_id}/all-excel.zip")
def download_all_excel(run_id: str):
    run_id = _run_id(run_id)
    keys = [k for k in store.list(f"runs/{run_id}/output/") if k.endswith((".xlsx", "Consolidated_Report.html"))]
    if not any(k.endswith(".xlsx") for k in keys):
        raise HTTPException(404)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k in sorted(keys):
            z.writestr(k.rsplit("/", 1)[-1], store.get(k) or b"")
    buf.seek(0)
    name = f"marketing-reports-{run_id}.zip"
    return StreamingResponse(iter(lambda: buf.read(64 * 1024), b""), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/runs/{run_id}/{filename}")
def get_output(run_id: str, filename: str, download: int = 0):
    run_id, name = _run_id(run_id), _safe(filename)
    body = None if name == "manifest.json" else store.stream(f"runs/{run_id}/output/{name}")
    if body is None:
        raise HTTPException(404)
    headers = {"Cache-Control": "private, no-store"}
    if download or not name.endswith(".html"):
        headers["Content-Disposition"] = f'attachment; filename="{name}"'
    return StreamingResponse(body, media_type=content_type(name), headers=headers)


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("REPORT_PORT", "8787"))
    print(f"Report Automation running at http://localhost:{port}")
    uvicorn.run(app, host="127.0.0.1", port=port)

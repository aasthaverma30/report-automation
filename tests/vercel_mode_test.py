"""Exercise the Vercel code paths (password, signed browser uploads, Blob storage, processing, downloads)
against an in-memory stand-in for the Vercel Blob SDK. Run:  uv run python tests/vercel_mode_test.py <xlsx>"""
import base64, contextlib, hashlib, hmac, io, json, os, sys, types, zipfile
from pathlib import Path

os.environ.update(VERCEL="1", APP_PASSWORD="test-pass", BLOB_READ_WRITE_TOKEN="vercel_blob_rw_FakeStore_secret123")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

class NotFound(FileNotFoundError): pass
DATA = {}
fake = types.SimpleNamespace(
    BlobNotFoundError=NotFound,
    put_blob=lambda k, b, **kw: DATA.__setitem__(k, bytes(b)),
    get_blob=lambda k, **kw: types.SimpleNamespace(body=DATA[k]) if k in DATA else (_ for _ in ()).throw(NotFound(k)),
    head_blob=lambda k: True if k in DATA else (_ for _ in ()).throw(NotFound(k)),
    query_blobs=lambda prefix=None, **kw: [types.SimpleNamespace(pathname=k) for k in sorted(DATA) if k.startswith(prefix or "")],
    stream_blob=lambda k, **kw: contextlib.nullcontext(iter([DATA[k][i:i + 1000] for i in range(0, len(DATA[k]), 1000)])),
    delete_blob=lambda ks: [DATA.pop(k, None) for k in ([ks] if isinstance(ks, str) else ks)],
)
import reporter.storage as storage
storage.BlobStore.__init__ = lambda self, token: (setattr(self, "blob", fake), setattr(self, "token", token))[0]

from fastapi.testclient import TestClient
import app as appmod
c = TestClient(appmod.app, base_url="https://testserver")
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg) or (cond or sys.exit(1))

ok(c.get("/", follow_redirects=False).status_code == 303, "signed-out visitor is sent to /login")
ok(c.get("/api/runs").status_code == 401, "API refuses without login")
ok(c.get("/runs/x/Report.xlsx", follow_redirects=False).status_code == 303, "downloads refuse without login")
ok("wrong" in c.post("/login", data={"password": "nope"}).text.lower(), "wrong password rejected")
c.post("/login", data={"password": "test-pass"})
ok(c.get("/", follow_redirects=False).status_code == 200, "correct password opens the app")
ok(c.get("/api/config").json()["upload"] == "blob", "app runs in Blob mode")

rid = c.post("/api/runs", json={"client": "Anakage", "period": "June 2026", "currency": "₹"}).json()["id"]
path = f"runs/{rid}/uploads/linkedin/LinkedIn Ads (1).xlsx"
r = c.post("/api/blob-token", json={"type": "blob.generate-client-token", "payload": {"pathname": path}})
tok = r.json()["clientToken"]
ok(tok.startswith("vercel_blob_client_FakeStore_"), "upload token issued for the run's own path")
sig, payload = base64.b64decode(tok.split("_", 4)[4]).decode().split(".", 1)
ok(hmac.compare_digest(sig, hmac.new(b"vercel_blob_rw_FakeStore_secret123", payload.encode(), hashlib.sha256).hexdigest()), "token signature verifies")
ok(json.loads(base64.b64decode(payload))["pathname"] == path, "token is locked to that one path")
for bad in [f"runs/{rid}/output/x.html", f"runs/{rid}/uploads/hack/x.csv", f"runs/other-run/uploads/email/x.csv", "x.csv"]:
    ok(c.post("/api/blob-token", json={"type": "blob.generate-client-token", "payload": {"pathname": bad}}).status_code == 400, f"token refused for {bad}")

DATA[path] = Path(sys.argv[1]).read_bytes()          # what the browser's direct upload does
lines = [json.loads(l) for l in c.post(f"/api/runs/{rid}/process").text.splitlines() if l.strip()]
final = lines[-1]
ok(final.get("state") == "done", f"processing finished ({len(lines) - 1} progress updates)")
ok(any(k.endswith("/output/LinkedIn_Report.xlsx") for k in DATA), "reports saved to Blob")
runs = c.get("/api/runs").json()
ok(runs and runs[0]["id"] == rid and runs[0]["state"] == "done", "run appears in Your reports")
x = c.get(f"/runs/{rid}/LinkedIn_Report.xlsx")
ok(x.status_code == 200 and x.content[:2] == b"PK" and "attachment" in x.headers["content-disposition"], "Excel download streams")
h = c.get(f"/runs/{rid}/Consolidated_Report.html")
ok(h.status_code == 200 and "text/html" in h.headers["content-type"], "web report opens inline")
z = zipfile.ZipFile(io.BytesIO(c.get(f"/runs/{rid}/all-excel.zip").content))
ok(len(z.namelist()) >= 3, f"ZIP has {len(z.namelist())} files")
ok(c.get(f"/runs/{rid}/manifest.json").status_code == 404, "internal manifest not downloadable")
c.get("/logout")
ok(c.get("/api/runs").status_code == 401, "sign out locks it again")
os.environ["APP_PASSWORD"] = ""; appmod.PASSWORD = ""
ok(c.get("/").status_code == 503, "on Vercel without APP_PASSWORD the app stays locked")
print("ALL PASSED")

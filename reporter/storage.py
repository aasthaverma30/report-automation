"""Where runs live: the local `runs/` folder on your PC, or a private Vercel Blob store when deployed.

Keys look like  runs/<id>/meta.json,  runs/<id>/uploads/<channel>/<file>,  runs/<id>/output/<file>.
Vercel Blob is used when BLOB_READ_WRITE_TOKEN is set (Vercel adds it when you connect a Blob store
with a read-write token; the token is also what signs the browser's direct uploads).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import time
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
CHUNK = 64 * 1024


def content_type(name: str) -> str:
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


class LocalStore:
    kind = "local"

    def __init__(self, root: Path):
        self.root = root

    def _p(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("bad key")
        return p

    def put(self, key: str, data: bytes):
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def get(self, key: str) -> bytes | None:
        p = self._p(key)
        return p.read_bytes() if p.is_file() else None

    def list(self, prefix: str) -> list[str]:
        base = self._p(prefix.rstrip("/")) if prefix.strip("/") else self.root
        if not base.exists():
            return []
        return sorted(str(f.relative_to(self.root)).replace("\\", "/") for f in base.rglob("*")
                      if f.is_file() and not f.name.endswith(".tmp"))

    def stream(self, key: str) -> Iterator[bytes] | None:
        p = self._p(key)
        if not p.is_file():
            return None

        def gen():
            with p.open("rb") as fh:
                while chunk := fh.read(CHUNK):
                    yield chunk
        return gen()

    def delete_prefix(self, prefix: str):
        for k in self.list(prefix):
            self._p(k).unlink(missing_ok=True)


class BlobStore:
    kind = "blob"

    def __init__(self, token: str):
        from vercel.blob import sync as blob   # only needed when deployed
        self.blob = blob
        self.token = token

    def put(self, key: str, data: bytes):
        self.blob.put_blob(key, data, access="private", allow_overwrite=True, content_type=content_type(key))

    def get(self, key: str) -> bytes | None:
        try:
            return self.blob.get_blob(key, access="private").body
        except self.blob.BlobNotFoundError:
            return None

    def list(self, prefix: str) -> list[str]:
        return sorted(item.pathname for item in self.blob.query_blobs(prefix=prefix))

    def stream(self, key: str) -> Iterator[bytes] | None:
        try:
            self.blob.head_blob(key)
        except self.blob.BlobNotFoundError:
            return None

        def gen():
            with self.blob.stream_blob(key, access="private") as download:
                yield from download
        return gen()

    def delete_prefix(self, prefix: str):
        keys = self.list(prefix)
        for i in range(0, len(keys), 1000):
            self.blob.delete_blob(keys[i:i + 1000])

    # ---- browser (client) uploads: same token format as @vercel/blob's generateClientTokenFromReadWriteToken
    def client_token(self, pathname: str, max_bytes: int, valid_seconds: int = 3600) -> str:
        store_id = self.token.split("_")[3]
        options = {"maximumSizeInBytes": max_bytes, "allowOverwrite": True, "pathname": pathname,
                   "validUntil": int(time.time() * 1000) + valid_seconds * 1000}
        payload = base64.b64encode(json.dumps(options, separators=(",", ":")).encode()).decode()
        sig = hmac.new(self.token.encode(), payload.encode(), hashlib.sha256).hexdigest()
        return f"vercel_blob_client_{store_id}_" + base64.b64encode(f"{sig}.{payload}".encode()).decode()


def get_store():
    token = os.environ.get("BLOB_READ_WRITE_TOKEN")
    return BlobStore(token) if token else LocalStore(ROOT)

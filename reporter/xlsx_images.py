"""Pictures embedded in Excel sheets (e.g. a "Creative" column with one ad image per row).

Each picture is matched to the sheet row its centre sits on; that row's cells, read against the table header
above it, give the ad name, status and metrics shown next to the creative in the reports.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
from PIL import Image

from .channels import DIMENSION_SYNONYMS
from .parsers import match_dimension, match_metric, norm, to_number

EMU_PER_PT = 12700
DEFAULT_ROW_PT = 15.0


def _row_heights(ws):
    default = ws.sheet_format.defaultRowHeight or DEFAULT_ROW_PT
    return lambda r: (ws.row_dimensions[r].height if r in ws.row_dimensions and ws.row_dimensions[r].height else default)


def _centre_row(ws, anchor) -> tuple[int, int]:
    """1-based (row, col) of the cell under the picture's centre."""
    h = _row_heights(ws)
    fr = anchor._from
    to = getattr(anchor, "to", None)
    if to is not None:
        start = fr.row, fr.rowOff / EMU_PER_PT
        end = to.row, to.rowOff / EMU_PER_PT
        # walk rows (0-based in anchors) accumulating points
        def y(row0, off):
            return sum(h(r + 1) for r in range(row0)) + off
        cy = (y(*start) + y(*end)) / 2
    else:  # oneCellAnchor: from + extent
        ext = getattr(anchor, "ext", None)
        hgt = (ext.height / EMU_PER_PT) if ext is not None and getattr(ext, "height", None) else h(fr.row + 1)
        cy = sum(h(r + 1) for r in range(fr.row)) + fr.rowOff / EMU_PER_PT + hgt / 2
    acc, r = 0.0, 0
    while acc + h(r + 1) <= cy and r < 100000:
        acc += h(r + 1)
        r += 1
    return r + 1, fr.col + 1


def _is_header_row(vals) -> bool:
    texts = [v for v in vals if isinstance(v, str) and v.strip() and np.isnan(to_number(v))]
    known = sum(1 for v in texts if match_metric(v) or match_dimension(v) or norm(v) in ("creative", "image", "status"))
    return len(texts) >= 2 and known >= 2


def _read_row(ws, r):
    return [c.value for c in ws[r]] if r <= ws.max_row else []


def extract(path: Path, out_dir: Path, source: str) -> tuple[list[dict], list[str]]:
    """Returns one entry per sheet that has pictures: {"file", "sheet", "crops": [...]} and notes."""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(path, data_only=True)
    except Exception as e:  # noqa: BLE001
        return [], [f"{source}: could not read pictures ({e})"]
    out, notes = [], []
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9]+", "_", Path(source).stem).strip("_")[:40]
    for ws in wb.worksheets:
        pics = getattr(ws, "_images", [])
        if not pics:
            continue
        crops = []
        placed = []
        for img in pics:
            try:
                row, col = _centre_row(ws, img.anchor)
            except Exception:  # noqa: BLE001
                row, col = None, None
            placed.append((row or 10**9, col or 0, img))
        placed.sort(key=lambda x: (x[0], x[1]))
        for i, (row, col, img) in enumerate(placed, 1):
            try:
                data = img._data()
                with Image.open(io.BytesIO(data)) as im:
                    im = im.convert("RGBA") if im.mode in ("P", "LA") else im
                    fn = out_dir / f"{stem}_{re.sub(r'[^A-Za-z0-9]+', '_', ws.title)[:30]}_{i}.png"
                    if max(im.size) < 320:   # cell-sized thumbnails: enlarge for display (detail is limited to the source)
                        k = 320 / max(im.size)
                        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
                    im.save(fn)
            except Exception as e:  # noqa: BLE001
                notes.append(f"{source} [{ws.title}]: picture {i} could not be read ({e})")
                continue
            name, status, metrics, extra = None, None, {}, {}
            if row and row < 10**9:
                vals = _read_row(ws, row)
                header = None
                for hr in range(row - 1, max(0, row - 60), -1):
                    hv = _read_row(ws, hr)
                    if _is_header_row(hv):
                        header = hv
                        break
                if header:
                    for j, h in enumerate(header):
                        if j >= len(vals) or not isinstance(h, str) or vals[j] in (None, ""):
                            continue
                        v = vals[j]
                        m, d = match_metric(h), match_dimension(h)
                        if norm(h) == "status":
                            status = str(v).strip()
                        elif m and not np.isnan(to_number(v)):
                            metrics[m] = to_number(v)
                        elif d in ("ad", "campaign", "post") and not name:
                            name = str(v).strip()
                        elif isinstance(v, str) and j + 1 != col:
                            extra[h.strip()] = v.strip()
                if not name:
                    texts = [str(v).strip() for j, v in enumerate(vals) if isinstance(v, str) and v.strip()
                             and np.isnan(to_number(v)) and j + 1 != col and str(v).strip() != status]
                    name = texts[0] if texts else None
            name = re.sub(r"\s*\n\s*", " · ", name) if name else f"Creative {i}"
            crops.append({"name": name, "path": str(fn), "metrics": metrics, "status": status, "row": row,
                          "sheet": ws.title, "feedback": None, "extra": extra})
        if crops:
            out.append({"file": f"{source} › {ws.title}", "sheet": ws.title, "crops": crops})
            notes.append(f"{source} [{ws.title}]: {len(crops)} creative image{'s' if len(crops) != 1 else ''} found in the sheet "
                         "and matched to their rows")
    return out, notes

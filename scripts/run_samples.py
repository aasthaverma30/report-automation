"""Run the full pipeline on samples/ without the web UI (smoke test)."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from reporter.pipeline import run  # noqa: E402

run_dir = ROOT / "runs" / "sample-test"
if run_dir.exists():
    shutil.rmtree(run_dir)
for ch_dir in (ROOT / "samples").iterdir():
    for f in ch_dir.iterdir():
        sub = "creatives" if (ch_dir.name == "linkedin" and f.suffix == ".png") else ""
        dst = run_dir / "uploads" / ch_dir.name / sub
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst / f.name)
m = run(run_dir, {"client": "Demo Co", "period": "November 2026", "currency": "₹", "use_ai": "--ai" in sys.argv},
        lambda p, msg: print(f"[{p:3.0f}%] {msg}"))
print("outputs:", [o["file"] for o in m["outputs"]])
print("notes:", m["notes"])
for s in m["recommendations"]["suggestions"]:
    print("-", s["title"], "|", s["evidence"][:100])

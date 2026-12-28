"""Run the pipeline with a fake Claude that 'finds' the 3 ads in samples/linkedin/ads_dashboard.png.
Verifies cropping, coordinate scaling, Excel Creatives sheet and web gallery without API calls."""
import shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from reporter import ai, pipeline

def fake_call_json(content, schema, system, **kw):
    if schema is ai.IMAGE_SCHEMA:
        txt = content[-1]["text"]
        import re
        w, h = map(int, re.search(r"It is (\d+)x(\d+) pixels", txt).groups())
        s = w / 1600  # sample image is 1600 wide; boxes given in the sent (resized) image's pixels
        ads = []
        data = [("Cut IT tickets by 40%", 48210, 312, 28400, 21), ("Patch compliance in 1 click", 39870, 141, 19950, 6), ("Self-healing endpoints demo", 22400, 198, 16300, 17)]
        for i, (n, imp, cl, sp, ld) in enumerate(data):
            x0 = 40 + i * 515
            ads.append({"name": n, "box": {"x0": int(x0 * s), "y0": int(110 * s), "x1": int((x0 + 480) * s), "y1": int(620 * s)},
                        "metrics": [{"name": "impressions", "value": imp}, {"name": "clicks", "value": cl}, {"name": "spend", "value": sp}, {"name": "leads", "value": ld}],
                        "creative_feedback": "Clear headline; add a customer logo for proof."})
        return {"kind": "ads_dashboard", "summary": "Campaign Manager ads view with 3 sponsored-content ads.", "overall_metrics": [], "rows": [], "ads": ads,
                "creative_feedback": "Strong colour contrast; CTAs are generic."}
    return None

ai._call_json = fake_call_json
ai._available = True
run_dir = ROOT / "runs" / "mock-ai-test"
shutil.rmtree(run_dir, ignore_errors=True)
d = run_dir / "uploads" / "linkedin" / "creatives"; d.mkdir(parents=True)
shutil.copy2(ROOT / "samples/linkedin/ads_dashboard.png", d)
shutil.copy2(ROOT / "samples/linkedin/campaign_performance.csv", run_dir / "uploads" / "linkedin")
m = pipeline.run(run_dir, {"client": "Demo Co", "period": "Nov 2026", "currency": "₹"}, lambda p, s: None)
crops = sorted((run_dir / "output/assets/linkedin/ads").glob("*.png"))
print("crops:", [c.name for c in crops])
from PIL import Image
for c in crops: print(c.name, Image.open(c).size)
print("outputs:", [o["file"] for o in m["outputs"]])

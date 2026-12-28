"""Generate deliberately messy sample exports (synthetic data) for testing."""
import io
import random
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from PIL import Image, ImageDraw, ImageFont

random.seed(7)
OUT = Path(__file__).resolve().parent.parent / "samples"
for d in ["email", "whatsapp", "linkedin", "ga4", "gsc", "bing"]:
    (OUT / d).mkdir(parents=True, exist_ok=True)
days = [date(2026, 11, 1) + timedelta(i) for i in range(30)]

# ---- Email: campaign export with junk rows on top, % strings, total row
rows = ["Campaign Report Export,,,,,,,", "Account: Demo Co,,,,,,,", "Generated: 01/12/2026,,,,,,,", ",,,,,,,",
        "Campaign Name,Send Date,Emails Sent,Delivered,Unique Opens,Open Rate,Unique Clicks,Unsubscribed,Bounced"]
subjects = ["Your Nov product update", "3 ways to cut IT tickets", "Webinar: Patch compliance", "Case study: 40% fewer tickets",
            "Last chance – webinar seats", "New: self-heal agent", "Black Friday offer inside", "Dec roadmap preview"]
for i, s in enumerate(subjects):
    sent = random.randint(4000, 9000)
    dlv = int(sent * random.uniform(.95, .99))
    op = int(dlv * random.uniform(.12, .32))
    cl = int(op * random.uniform(.05, .18))
    rows.append(f"\"{s}\",{days[i * 3 + 1].strftime('%d/%m/%Y')},\"{sent:,}\",\"{dlv:,}\",{op},{op / dlv * 100:.1f}%,{cl},{random.randint(3, 30)},{sent - dlv}")
rows.append("Total,,,,,,,,")
(OUT / "email" / "campaigns_nov.csv").write_text("\n".join(rows), encoding="utf-8")

# ---- WhatsApp: xlsx with a title block, odd headers
recs = []
for d in days:
    sent = random.randint(300, 1200)
    dl = int(sent * random.uniform(.85, .97))
    rd = int(dl * random.uniform(.55, .85))
    recs.append({"Broadcast Date": d.strftime("%d-%b-%Y"), "Template Name": random.choice(["offer_nov", "webinar_invite", "renewal_reminder"]),
                 "Messages Sent": sent, "Messages Delivered": dl, "Read": rd, "Replied": int(rd * random.uniform(.03, .14)),
                 "Button Clicks": int(rd * random.uniform(.05, .2)), "Failed": sent - dl})
df = pd.DataFrame(recs)
with pd.ExcelWriter(OUT / "whatsapp" / "wati_broadcast_report.xlsx") as xw:
    pd.DataFrame([["WhatsApp Broadcast Analytics"], ["Period: Nov 2026"], [""]]).to_excel(xw, sheet_name="Report", header=False, index=False)
    df.to_excel(xw, sheet_name="Report", startrow=4, index=False)

# ---- LinkedIn: UTF-16 tab-separated Campaign Manager style
lines = ["Campaign Performance Report (in INR)", "Report Start: 11/1/2026", "Report End: 11/30/2026", "Account: Demo Co", ""]
lines.append("\t".join(["Start Date (in UTC)", "Campaign Name", "Impressions", "Clicks", "Average CTR", "Total Spent", "Leads", "Total Engagements"]))
for d in days:
    for camp in ["TOFU – Video", "MOFU – Case study", "BOFU – Demo lead gen"]:
        imp = random.randint(1500, 6000)
        cl = int(imp * random.uniform(.002, .009))
        lines.append("\t".join([d.strftime("%m/%d/%Y"), camp, str(imp), str(cl), f"{cl / imp * 100:.2f}%", f"{cl * random.uniform(60, 140):.2f}",
                                str(int(cl * random.uniform(0, .15))), str(int(imp * random.uniform(.005, .02)))]))
(OUT / "linkedin" / "campaign_performance.csv").write_bytes("\n".join(lines).encode("utf-16"))

# ---- LinkedIn dashboard screenshot with 3 ad cards (synthetic)
W, H = 1600, 900
img = Image.new("RGB", (W, H), "#f3f2ef")
dr = ImageDraw.Draw(img)
try:
    font = ImageFont.truetype("arial.ttf", 22)
    small = ImageFont.truetype("arial.ttf", 18)
    big = ImageFont.truetype("arialbd.ttf", 30)
except OSError:
    font = small = big = ImageFont.load_default()
dr.rectangle([0, 0, W, 70], fill="#ffffff")
dr.text((30, 20), "Campaign Manager  ›  Ads", fill="#0a66c2", font=big)
ads = [("Cut IT tickets by 40%", "#257de0", "Impressions 48,210   Clicks 312   CTR 0.65%   Spend ₹28,400   Leads 21"),
       ("Patch compliance in 1 click", "#6a4ce2", "Impressions 39,870   Clicks 141   CTR 0.35%   Spend ₹19,950   Leads 6"),
       ("Self-healing endpoints demo", "#00b894", "Impressions 22,400   Clicks 198   CTR 0.88%   Spend ₹16,300   Leads 17")]
for i, (head, col, stats) in enumerate(ads):
    x0 = 40 + i * 515
    dr.rectangle([x0, 110, x0 + 480, 820], fill="#ffffff", outline="#dddddd")
    dr.text((x0 + 20, 125), "Demo Co · Promoted", fill="#666666", font=small)
    dr.rectangle([x0 + 20, 165, x0 + 460, 495], fill=col)
    dr.text((x0 + 45, 300), head, fill="#ffffff", font=big)
    dr.text((x0 + 20, 515), head + " – see how IT teams do it", fill="#191919", font=font)
    dr.rectangle([x0 + 330, 560, x0 + 460, 600], outline="#0a66c2", width=2)
    dr.text((x0 + 350, 568), "Learn more", fill="#0a66c2", font=small)
    for j, part in enumerate(stats.split("   ")):
        dr.text((x0 + 20, 640 + j * 32), part, fill="#191919", font=small)
img.save(OUT / "linkedin" / "ads_dashboard.png")

# ---- GA4: '#' comment lines + two tables in one CSV
ga = ["# ----------------------------------------", "# Reports snapshot", "# Start date: 20261101", "# End date: 20261130", "# ----------------------------------------", "",
      "Date,Active users,New users,Sessions,Engaged sessions,Key events,Average engagement time per session"]
for d in days:
    s = random.randint(700, 1400)
    ga.append(f"{d.strftime('%Y%m%d')},{int(s * .8)},{int(s * .55)},{s},{int(s * random.uniform(.45, .65))},{random.randint(8, 30)},{random.uniform(40, 110):.1f}")
ga += ["", "Session source / medium,Sessions,Engaged sessions,Key events"]
for src, s in [("google / organic", 12000), ("(direct) / (none)", 6000), ("linkedin / paid", 3500), ("newsletter / email", 2600), ("whatsapp / broadcast", 1400), ("bing / organic", 900)]:
    ga.append(f"{src},{s},{int(s * random.uniform(.4, .7))},{int(s * random.uniform(.005, .03))}")
(OUT / "ga4" / "ga4_snapshot.csv").write_text("\n".join(ga), encoding="utf-8")

# ---- GSC: zip with Queries / Pages / Dates
qs = ["endpoint management software", "patch management tool", "it helpdesk automation", "anakage", "self healing it", "remote desktop support tool",
      "it asset management india", "device compliance software", "automate it tickets", "windows patch compliance"]
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    q = pd.DataFrame({"Top queries": qs, "Clicks": [random.randint(5, 400) for _ in qs], "Impressions": [random.randint(800, 20000) for _ in qs],
                      "CTR": [""] * len(qs), "Position": [round(random.uniform(1.2, 18), 1) for _ in qs]})
    q["CTR"] = (q["Clicks"] / q["Impressions"] * 100).round(2).astype(str) + "%"
    z.writestr("Queries.csv", q.to_csv(index=False))
    p = pd.DataFrame({"Top pages": [f"https://example.com/{s}" for s in ["", "patch-management", "helpdesk", "blog/self-healing", "pricing"]],
                      "Clicks": [900, 420, 210, 160, 90], "Impressions": [30000, 21000, 15000, 18000, 4000], "CTR": ["3%", "2%", "1.4%", "0.89%", "2.25%"], "Position": [4.1, 7.9, 9.2, 12.4, 6.0]})
    z.writestr("Pages.csv", p.to_csv(index=False))
    dd = pd.DataFrame({"Date": [d.isoformat() for d in days], "Clicks": [random.randint(40, 90) for _ in days],
                       "Impressions": [random.randint(2500, 3500) for _ in days], "CTR": ["2%"] * 30, "Position": [round(random.uniform(8, 11), 1) for _ in days]})
    z.writestr("Dates.csv", dd.to_csv(index=False))
(OUT / "gsc" / "search_console_export.zip").write_bytes(buf.getvalue())

# ---- Bing keywords
b = pd.DataFrame({"Keyword": qs[:7], "Impressions": [random.randint(100, 3000) for _ in range(7)], "Clicks": [random.randint(1, 60) for _ in range(7)],
                  "Avg. Position": [round(random.uniform(2, 15), 1) for _ in range(7)]})
b.to_csv(OUT / "bing" / "bing_keywords.csv", index=False)
print("samples written to", OUT)

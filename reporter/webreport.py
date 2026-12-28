"""Single-file interactive HTML report (Chart.js). Images are embedded so the file can be emailed/shared."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from PIL import Image

from .channels import METRIC_LABELS, MONEY_METRICS, PERCENT_METRICS, LOWER_IS_BETTER


def _thumb(path: str, max_side=1100) -> str | None:
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((max_side, max_side))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=82)
            return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        return None


def _payload(results, overview, rec, meta):
    chans = []
    for r in results.values():
        imgs = []
        for im in r["images"]:
            imgs.append({"file": im["file"], "src": _thumb(im["path"]), "summary": im.get("summary"), "feedback": im.get("feedback"),
                         "kind": im.get("kind"),
                         "crops": [{"name": c["name"], "src": _thumb(c["path"], 800), "metrics": c["metrics"], "feedback": c.get("feedback"),
                                    "status": c.get("status"), "embedded": im.get("kind") == "embedded"} for c in im.get("crops", [])]})
        chans.append({k: r[k] for k in ("key", "label", "color", "files", "notes", "kpis", "funnel", "timeseries", "breakdowns",
                                         "opportunities", "insights", "totals", "derived")} | {"images": imgs})
    return {"meta": meta, "overview": overview, "rec": rec, "channels": chans,
            "labels": METRIC_LABELS, "percent": sorted(PERCENT_METRICS | {"ctr", "open_rate", "bounce_rate", "engagement_rate"}),
            "money": sorted(MONEY_METRICS), "lower": sorted(LOWER_IS_BETTER)}


def write_web_report(path: Path, results, overview, rec, meta):
    payload = _payload(results, overview, rec, meta)
    # Excel files written next to this report: linked as downloads (relative links work on the server and in an unzipped folder)
    xl = sorted(Path(path).parent.glob("*.xlsx"), key=lambda f: (not f.name.startswith("Consolidated"), f.name))
    payload["downloads"] = [{"file": f.name, "label": "Consolidated (all channels)" if f.name.startswith("Consolidated")
                             else f.stem.replace("_Report", "").replace("_", " ")} for f in xl]
    data = json.dumps(payload, default=str).replace("</", "<\\/")
    chartjs = (Path(__file__).parent / "vendor" / "chart.umd.min.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    html = TEMPLATE.replace("__CHARTJS__", chartjs).replace("__DATA__", data).replace("__TITLE__", (meta.get("client") or "Marketing") + " – consolidated report")
    Path(path).write_text(html, encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<script>__CHARTJS__</script>
<style>
:root{--page:#f4f5f7;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--axis:#c2c2c2;--navy:#0e3d7e;--blue:#1b64be;
--good:#006c10;--goodbg:#e6f4e8;--warn:#8a5a00;--warnbg:#fff4d6;--crit:#b42324;--critbg:#fde8e8;--info:#1b64be;--infobg:#e8f1fc;
--r:14px;--shadow:0 1px 2px rgba(16,24,40,.06),0 4px 16px rgba(16,24,40,.05)}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,"Segoe UI",system-ui,-apple-system,sans-serif;background:var(--page);color:var(--ink);font-size:14px;line-height:1.5}
.hero{background:radial-gradient(1200px 400px at 85% -10%,#2b7de9 0%,transparent 60%),linear-gradient(135deg,#0b2c5c,#0e3d7e 55%,#1757ac);color:#fff;padding:40px 48px 92px}
.hero .eyebrow{text-transform:uppercase;letter-spacing:.14em;font-size:11px;opacity:.75;font-weight:600}
.hero h1{font-size:34px;line-height:1.15;margin:8px 0 10px;max-width:980px;font-weight:750;letter-spacing:-.01em}
.hero p{max-width:900px;opacity:.9;font-size:15px;margin:0}
.hero .chips{display:flex;gap:8px;margin-top:18px;flex-wrap:wrap}
.chip{background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.22);border-radius:99px;padding:4px 12px;font-size:12px}
nav{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.92);backdrop-filter:blur(10px);border-bottom:1px solid var(--grid);
display:flex;gap:4px;padding:0 40px;overflow-x:auto}
nav button{border:0;background:none;padding:14px 14px 12px;font:inherit;font-weight:600;color:var(--ink2);cursor:pointer;border-bottom:3px solid transparent;white-space:nowrap;display:flex;align-items:center;gap:8px}
nav button .dot{width:9px;height:9px;border-radius:50%}
nav button.dlnav{margin-left:auto;background:#107c41;color:#fff;border-radius:8px;margin-top:7px;margin-bottom:7px;padding:7px 14px;border-bottom:0}
.downloads{margin-top:18px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.22);border-radius:14px;padding:14px 16px;transition:box-shadow .3s}
.downloads.flash{box-shadow:0 0 0 4px #00b894}
.downloads h3{margin:0 0 10px;font-size:14px;letter-spacing:.02em}
.downloads .row{display:flex;gap:8px;flex-wrap:wrap}
.downloads a{display:inline-flex;align-items:center;gap:7px;background:#fff;color:#191919;text-decoration:none;border-radius:8px;padding:7px 12px;font-size:13px;font-weight:600}
.downloads a:hover{box-shadow:0 4px 14px rgba(0,0,0,.25)}
.downloads a i{font-style:normal;font-size:10px;font-weight:800;color:#fff;background:#107c41;border-radius:4px;padding:2px 5px}
.downloads a.zip{background:#107c41;color:#fff}.downloads a.zip i{background:#0b5c30}
nav button.active{color:var(--ink);border-bottom-color:var(--navy)}
main{max-width:1320px;margin:-64px auto 60px;padding:0 32px;position:relative}
.section{display:none}.section.active{display:block;animation:fade .25s ease}
@keyframes fade{from{opacity:0;transform:translateY(6px)}to{opacity:1}}
.card{background:var(--surface);border-radius:var(--r);box-shadow:var(--shadow);padding:22px;margin-bottom:20px}
.card h2{font-size:17px;margin:0 0 4px}.card .sub{color:var(--ink2);font-size:12.5px;margin:0 0 14px}
.grid{display:grid;gap:20px}.g2{grid-template-columns:repeat(2,minmax(0,1fr))}.g3{grid-template-columns:repeat(3,minmax(0,1fr))}
@media(max-width:900px){.g2,.g3{grid-template-columns:1fr}.hero{padding:28px 22px 80px}main{padding:0 14px}nav{padding:0 10px}}
.kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:14px}
.kpi{background:var(--surface);border-radius:12px;box-shadow:var(--shadow);padding:16px 18px;border-top:3px solid var(--c,#1b64be)}
.kpi .l{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--ink2);font-weight:650}
.kpi .v{font-size:27px;font-weight:750;letter-spacing:-.01em;margin:4px 0 2px;font-variant-numeric:tabular-nums}
.kpi .d{font-size:12px;color:var(--ink2)}.up{color:var(--good)}.down{color:var(--crit)}
.hero-kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:20px}
@media(max-width:900px){.hero-kpis{grid-template-columns:repeat(2,1fr)}}
.chan-cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:16px}
.chan{background:var(--surface);border-radius:12px;box-shadow:var(--shadow);padding:18px;cursor:pointer;border-left:5px solid var(--c);transition:transform .15s}
.chan:hover{transform:translateY(-2px)}
.chan h3{margin:0 0 10px;font-size:15px}.chan .row{display:flex;justify-content:space-between;font-size:13px;padding:3px 0;border-bottom:1px dashed var(--grid)}
.chan .row b{font-variant-numeric:tabular-nums}.chan .tags{margin-top:10px;display:flex;gap:6px}
.tag{font-size:11px;font-weight:650;border-radius:6px;padding:2px 8px}
.t-good{background:var(--goodbg);color:var(--good)}.t-warning{background:var(--warnbg);color:var(--warn)}.t-critical{background:var(--critbg);color:var(--crit)}.t-info{background:var(--infobg);color:var(--info)}
.chart-box{position:relative;height:300px}
.funnel{display:flex;flex-direction:column;gap:6px}
.fstage{display:grid;grid-template-columns:150px 1fr 120px;align-items:center;gap:12px}
.fbar-wrap{display:flex;justify-content:center}
.fbar{height:44px;border-radius:6px;display:flex;align-items:center;justify-content:center;color:#fff;font-weight:700;font-variant-numeric:tabular-nums;min-width:60px;transition:width .6s cubic-bezier(.2,.8,.2,1);position:relative}
.fbar:hover{filter:brightness(1.08)}
.fname{font-weight:600;text-align:right}.fstep{font-size:12px;color:var(--ink2)}
.fdrop{grid-column:2;text-align:center;font-size:11.5px;color:var(--ink2);margin:-2px 0}
.ins{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:10px;margin-bottom:8px}
.ins .tag{flex:none;margin-top:1px}
.ins.good{background:var(--goodbg)}.ins.warning{background:var(--warnbg)}.ins.critical{background:var(--critbg)}.ins.info{background:var(--infobg)}
.seg{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}
.seg button{border:1px solid var(--grid);background:#fff;border-radius:99px;padding:5px 12px;font:inherit;font-size:12.5px;cursor:pointer;color:var(--ink2)}
.seg button.active{background:var(--ink);color:#fff;border-color:var(--ink)}
select,input[type=search]{font:inherit;padding:7px 10px;border:1px solid var(--grid);border-radius:8px;background:#fff}
.tbl-wrap{overflow:auto;max-height:460px;border:1px solid var(--grid);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:13px}
th{position:sticky;top:0;background:#fafafa;text-align:right;padding:9px 12px;border-bottom:1px solid var(--grid);font-weight:650;color:var(--ink2);cursor:pointer;user-select:none;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
td{padding:8px 12px;border-bottom:1px solid #f0f0f0;text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td:first-child{max-width:420px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
tr:hover td{background:#f7f9fc}
td .bar{display:inline-block;height:6px;border-radius:3px;margin-right:6px;vertical-align:middle;opacity:.75}
.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}
.shot{border:1px solid var(--grid);border-radius:12px;overflow:hidden;background:#fff;display:flex;flex-direction:column}
.shot img{width:100%;height:200px;object-fit:cover;object-position:top;cursor:zoom-in;background:#f2f2f2}
.shot img.fit{object-fit:contain;object-position:center;height:230px;padding:8px}
.st{display:inline-block;font-size:11px;font-weight:700;border-radius:99px;padding:2px 9px;margin-bottom:6px}
.st.on{background:#e3f6ea;color:#006c10}.st.off{background:#f2f2f2;color:#666}
.shot .body{padding:12px 14px}.shot h4{margin:0 0 6px;font-size:13.5px}
.mchips{display:flex;flex-wrap:wrap;gap:5px;margin:6px 0}.mchip{background:#f2f4f7;border-radius:6px;padding:2px 7px;font-size:11.5px}
.mchip b{font-variant-numeric:tabular-nums}
.muted{color:var(--ink2);font-size:12.5px}
.source-shot{display:grid;grid-template-columns:minmax(0,360px) 1fr;gap:18px;margin-bottom:18px;align-items:start}
@media(max-width:900px){.source-shot{grid-template-columns:1fr}}
.source-shot img{width:100%;border-radius:10px;border:1px solid var(--grid);cursor:zoom-in}
.recs{display:grid;gap:16px}
.rec{background:#fff;border-radius:var(--r);box-shadow:var(--shadow);padding:22px 24px;display:grid;grid-template-columns:56px 1fr;gap:14px}
.rec .num{width:46px;height:46px;border-radius:12px;background:linear-gradient(135deg,#0e3d7e,#2370cd);color:#fff;font-weight:800;font-size:20px;display:flex;align-items:center;justify-content:center}
.rec h3{margin:0 0 6px;font-size:17px}.rec .meta{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.rec .ev{background:#f7f9fc;border-left:3px solid var(--blue);padding:8px 12px;border-radius:0 8px 8px 0;font-size:13px;margin-bottom:10px}
.rec ul{margin:0 0 10px;padding-left:0;list-style:none}.rec li{padding:4px 0 4px 26px;position:relative}
.rec li:before{content:"";position:absolute;left:4px;top:9px;width:12px;height:12px;border:2px solid var(--blue);border-radius:4px}
.rec .impact{font-size:13px}.rec .impact b{color:var(--good)}
.lightbox{position:fixed;inset:0;background:rgba(10,14,22,.86);display:none;align-items:center;justify-content:center;z-index:50;padding:30px;cursor:zoom-out}
.lightbox img{max-width:100%;max-height:100%;border-radius:8px}
.empty{padding:30px;text-align:center;color:var(--ink2)}
footer{text-align:center;color:var(--ink2);font-size:12px;padding:20px}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--ink2);margin-top:8px}.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px}
@media print{nav{display:none}.downloads{display:none}.section{display:block!important;page-break-before:always}main{margin-top:20px}}
</style>
</head>
<body>
<nav id="nav"></nav>
<header class="hero">
  <div class="eyebrow" id="eyebrow"></div>
  <h1 id="headline"></h1>
  <p id="execsum"></p>
  <div class="chips" id="herochips"></div>
  <div class="downloads" id="downloads"></div>
</header>
<main id="main"></main>
<div class="lightbox" id="lb" onclick="this.style.display='none'"><img id="lbimg" alt=""></div>
<footer id="foot"></footer>
<script>
const D = __DATA__;
const L = D.labels, PCT = new Set(D.percent), MONEY = new Set(D.money), LOWER = new Set(D.lower);
const CUR = D.meta.currency || "₹";
const $ = (s, el=document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const lab = m => L[m] || String(m).replace(/_/g," ").replace(/\b\w/g, c=>c.toUpperCase());
function fmt(m, v){
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  if (PCT.has(m)) return (v*100).toFixed(Math.abs(v) < .1 ? 2 : 1) + "%";
  if (MONEY.has(m)) return CUR + (Math.abs(v) < 100 ? v.toLocaleString(undefined,{maximumFractionDigits:2}) : Math.round(v).toLocaleString());
  if (m === "position") return v.toFixed(1);
  if (m === "roas") return v.toFixed(2) + "x";
  if (m === "avg_engagement_time") return Math.floor(v/60) + "m " + String(Math.round(v%60)).padStart(2,"0") + "s";
  if (Math.abs(v) >= 1e6) return (v/1e6).toFixed(2) + "M";
  if (Math.abs(v) >= 1e4) return (v/1e3).toFixed(1) + "K";
  return Math.abs(v) >= 100 || Number.isInteger(v) ? Math.round(v).toLocaleString() : v.toFixed(2);
}
const SEVTAG = {good:"Strength", warning:"Watch", critical:"Problem", info:"Note"};

Chart.defaults.font.family = 'Inter,"Segoe UI",system-ui,sans-serif';
Chart.defaults.color = "#666";
Chart.defaults.plugins.tooltip.backgroundColor = "#191919";
Chart.defaults.plugins.tooltip.padding = 10;
Chart.defaults.plugins.tooltip.cornerRadius = 8;
Chart.defaults.plugins.legend.display = false;
const gridOpt = {color:"#e7e7e7", drawTicks:false}, axisOpt = {color:"#c2c2c2"};

// ---------------------------------------------------------------- header
const ov = D.overview, rec = D.rec;
$("#eyebrow").textContent = [D.meta.client, D.meta.period].filter(Boolean).join("  ·  ") || "Consolidated marketing report";
$("#headline").textContent = rec.headline || "Consolidated marketing report";
$("#execsum").textContent = rec.executive_summary || ov.summary_text;
$("#herochips").innerHTML = D.channels.map(c => `<span class="chip">● ${esc(c.label)}</span>`).join("") +
  `<span class="chip">${rec.source === "ai" ? "Analysed by Claude" : "Rule-based analysis"}</span>`;
$("#foot").textContent = "Generated " + new Date().toLocaleString() + " · Report Automation";

// ---------------------------------------------------------------- nav + sections
const tabs = [{id:"overview", label:"Overview", color:"#0e3d7e"}, ...D.channels.map(c=>({id:c.key,label:c.label,color:c.color})), {id:"recs", label:"5 Expert Suggestions", color:"#006c10"}];
const nav = $("#nav"), main = $("#main");
tabs.forEach(t => {
  const b = document.createElement("button");
  b.innerHTML = `<span class="dot" style="background:${t.color}"></span>${esc(t.label)}`;
  b.onclick = () => show(t.id);
  b.dataset.id = t.id;
  nav.appendChild(b);
  const s = document.createElement("section");
  s.className = "section"; s.id = "sec-" + t.id;
  main.appendChild(s);
});
const built = {};
function show(id){
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b.dataset.id === id));
  document.querySelectorAll(".section").forEach(s => s.classList.toggle("active", s.id === "sec-" + id));
  if (!built[id]) { built[id] = true; (id === "overview" ? buildOverview : id === "recs" ? buildRecs : buildChannel)(id); }
  history.replaceState(null, "", "#" + id);
  if (window.scrollY > 300) window.scrollTo({top: 300, behavior: "smooth"});
}
function zoom(src){ $("#lbimg").src = src; $("#lb").style.display = "flex"; }

// ---------------------------------------------------------------- overview
function buildOverview(){
  const s = $("#sec-overview");
  const resp = ov.total_responses, out = ov.total_outcomes, spend = ov.total_spend;
  s.innerHTML = `
  <div class="hero-kpis">
    ${kpiHtml("Channels analysed", ov.channel_count, "#0e3d7e", new Set(D.channels.flatMap(c=>c.files.map(f=>f.split(" › ")[0]))).size + " files uploaded")}
    ${kpiHtml("Total responses", fmt("clicks", resp), "#257de0", (ov.response_label || "responses") + (ov.site_excluded && ov.site_excluded.length ? " (website analytics shown separately)" : ""))}
    ${kpiHtml("Total outcomes", fmt("conversions", out), "#00b894", (ov.outcome_label || "outcomes") + (ov.site_excluded && ov.site_excluded.length ? " – excludes " + ov.site_excluded.join(", ") + " (it measures the site all channels feed)" : ""))}
    ${kpiHtml("Spend tracked", spend ? fmt("spend", spend) : "–", "#f47230", spend && out ? "≈ " + fmt("spend", spend/out) + " per outcome" : "where spend was reported")}
  </div>
  <div class="card"><h2>Channels at a glance</h2><p class="sub">Click a channel to open its full report.</p><div class="chan-cards" id="chancards"></div></div>
  <div class="grid g3">
    <div class="card"><h2>Responses by channel</h2><p class="sub">Clicks, opens, reads or engaged sessions</p><div class="chart-box"><canvas id="c-resp"></canvas></div></div>
    <div class="card"><h2>Outcomes by channel</h2><p class="sub">Conversions, leads or replies</p><div class="chart-box"><canvas id="c-out"></canvas></div></div>
    <div class="card"><h2>Share of outcomes</h2><p class="sub">Which channel delivers the results</p><div class="chart-box"><canvas id="c-share"></canvas></div><div class="legend" id="share-legend"></div></div>
  </div>
  <div class="card"><h2>Funnel conversion by channel</h2><p class="sub">Each channel's funnel indexed to 100% at the top stage, so different volumes compare fairly.</p><div class="chart-box" style="height:340px"><canvas id="c-fun"></canvas></div><div class="legend" id="fun-legend"></div></div>
  <div class="card"><h2>Top recommendations</h2><p class="sub">Full detail in the <a href="#recs" onclick="show('recs');return false">5 Expert Suggestions</a> tab.</p>
    ${rec.suggestions.map((x,i)=>`<div class="ins ${x.priority==="High"?"critical":x.priority==="Medium"?"warning":"info"}"><span class="tag t-${x.priority==="High"?"critical":x.priority==="Medium"?"warning":"info"}">${i+1} · ${esc(x.priority)}</span><div><b>${esc(x.title)}</b> <span class="muted">— ${esc(x.channel)}</span></div></div>`).join("")}
  </div>`;
  const cc = $("#chancards");
  ov.rows.forEach(r => {
    const d = document.createElement("div");
    d.className = "chan"; d.style.setProperty("--c", r.color);
    d.onclick = () => show(r.channel);
    const rows = [[r.reach_metric, r.reach], [r.response_metric, r.response], [r.outcome_metric, r.outcome], [r.key_rate_metric, r.key_rate], ["spend", r.spend]]
      .filter(x => x[0] && x[1] !== null && x[1] !== undefined);
    d.innerHTML = `<h3>${esc(r.label)}</h3>${rows.map(([m,v])=>`<div class="row"><span>${esc(lab(m))}</span><b>${fmt(m,v)}</b></div>`).join("") || '<div class="muted">Screenshots / creatives only</div>'}
      <div class="tags">${r.good?`<span class="tag t-good">${r.good} strengths</span>`:""}${r.issues?`<span class="tag t-warning">${r.issues} to fix</span>`:""}${r.images?`<span class="tag t-info">${r.images} images</span>`:""}</div>`;
    cc.appendChild(d);
  });
  const labels = ov.rows.map(r=>r.label), colors = ov.rows.map(r=>r.color);
  const barOpts = (metricFn) => ({maintainAspectRatio:false, plugins:{tooltip:{callbacks:{label:ctx=>{const r=ov.rows[ctx.dataIndex];return ` ${fmt("clicks",ctx.raw)} ${lab(metricFn(r)||"").toLowerCase()}`}}}},
     scales:{y:{grid:gridOpt,border:{display:false},ticks:{callback:v=>fmt("clicks",v)}},x:{grid:{display:false},border:axisOpt}}});
  new Chart($("#c-resp"), {type:"bar", data:{labels, datasets:[{data:ov.rows.map(r=>r.response), backgroundColor:colors, borderRadius:{topLeft:4,topRight:4}, borderSkipped:"bottom", maxBarThickness:46}]}, options:barOpts(r=>r.response_metric)});
  new Chart($("#c-out"), {type:"bar", data:{labels, datasets:[{data:ov.rows.map(r=>r.outcome), backgroundColor:colors, borderRadius:{topLeft:4,topRight:4}, borderSkipped:"bottom", maxBarThickness:46}]}, options:barOpts(r=>r.outcome_metric)});
  const shareRows = ov.rows.filter(r=>r.outcome);
  new Chart($("#c-share"), {type:"doughnut", data:{labels:shareRows.map(r=>r.label), datasets:[{data:shareRows.map(r=>r.outcome), backgroundColor:shareRows.map(r=>r.color), borderColor:"#fff", borderWidth:2}]},
    options:{maintainAspectRatio:false, cutout:"62%", plugins:{tooltip:{callbacks:{label:ctx=>{const t=ctx.dataset.data.reduce((a,b)=>a+b,0);return ` ${ctx.label}: ${fmt("conversions",ctx.raw)} (${(ctx.raw/t*100).toFixed(0)}%)`}}}}}});
  $("#share-legend").innerHTML = shareRows.map(r=>`<span><i style="background:${r.color}"></i>${esc(r.label)}</span>`).join("");
  const fch = D.channels.filter(c=>c.funnel.length>=2);
  const maxStages = Math.max(0, ...fch.map(c=>c.funnel.length));
  new Chart($("#c-fun"), {type:"line", data:{labels:[...Array(maxStages)].map((_,i)=>"Stage "+(i+1)),
    datasets:fch.map(c=>({label:c.label, data:c.funnel.map(f=>f.pct_of_top), borderColor:c.color, backgroundColor:c.color, borderWidth:2, pointRadius:5, pointHoverRadius:7, stageNames:c.funnel.map(f=>f.label), raw:c.funnel.map(f=>f.value)}))},
    options:{maintainAspectRatio:false, interaction:{mode:"nearest", intersect:false},
      plugins:{tooltip:{callbacks:{label:ctx=>` ${ctx.dataset.label} · ${ctx.dataset.stageNames[ctx.dataIndex]}: ${fmt("clicks",ctx.dataset.raw[ctx.dataIndex])} (${fmt("ctr",ctx.raw)} of top)`}}},
      layout:{padding:{top:12}}, scales:{y:{type:"logarithmic", max:1, grid:gridOpt, border:{display:false}, ticks:{callback:v=>[1,.1,.01,.001,.0001].includes(+v.toPrecision(1))?fmt("ctr",v):""}}, x:{grid:{display:false}, border:axisOpt}}}});
  $("#fun-legend").innerHTML = fch.map(c=>`<span><i style="background:${c.color}"></i>${esc(c.label)}: ${c.funnel.map(f=>esc(f.label)).join(" → ")}</span>`).join("");
}
function kpiHtml(label, value, color, sub){ return `<div class="kpi" style="--c:${color}"><div class="l">${esc(label)}</div><div class="v">${value}</div><div class="d">${esc(sub||"")}</div></div>`; }

// ---------------------------------------------------------------- channel
function buildChannel(key){
  const c = D.channels.find(x=>x.key===key), s = $("#sec-"+key);
  const kpis = c.kpis.map(k=>{
    let d = "";
    if (k.trend !== null && k.trend !== undefined){ const up=k.trend>0, good=up!==k.lower_is_better; d += `<span class="${good?"up":"down"}">${up?"▲":"▼"} ${Math.abs(k.trend*100).toFixed(0)}%</span> vs first half`; }
    if (k.benchmark_display) d += (d?" · ":"") + "benchmark " + esc(k.benchmark_display);
    return `<div class="kpi" style="--c:${c.color}"><div class="l">${esc(k.label)}</div><div class="v">${esc(k.display)}</div><div class="d">${d||"&nbsp;"}</div></div>`;
  }).join("");
  s.innerHTML = `
   <div class="kpis" style="margin-bottom:20px">${kpis || '<div class="card empty">No numeric metrics were recognised for this channel. See notes below.</div>'}</div>
   <div class="grid ${c.funnel.length >= 2 ? "g2" : ""}">
     ${c.funnel.length >= 2 ? `<div class="card"><h2>Funnel</h2><p class="sub">Volume at each stage and the conversion between stages. Hover a stage for detail.</p><div id="fun-${key}"></div></div>` : ""}
     <div class="card"><h2>Key insights</h2><p class="sub">What the numbers say</p>${c.insights.map(i=>`<div class="ins ${i.severity}"><span class="tag t-${i.severity}">${SEVTAG[i.severity]}</span><div>${esc(i.text)}</div></div>`).join("") || '<div class="empty">Upload more data for insights.</div>'}</div>
   </div>
   <div class="card" id="trend-${key}"></div>
   <div class="card" id="bd-${key}"></div>
   <div id="opp-${key}"></div>
   <div id="img-${key}"></div>
   <div class="card"><h2>Source files</h2><p class="sub">${c.files.map(esc).join(" · ")}</p>${c.notes.length?`<div class="muted">${c.notes.map(esc).join("<br>")}</div>`:""}</div>`;
  // funnel
  const fwrap = $("#fun-"+key);
  if (c.funnel.length >= 2){
    const max = c.funnel[0].value;
    fwrap.innerHTML = '<div class="funnel">' + c.funnel.map((f,i)=>{
      const w = Math.max(14, Math.sqrt(f.value/max)*100);
      const shade = `color-mix(in srgb, ${c.color} ${100 - i*12}%, #0b0b0b ${i*12}%)`;
      const drop = i>0 ? `<div class="fdrop">↓ ${fmt("ctr", f.step_rate)} continue · ${fmt("clicks", c.funnel[i-1].value - f.value)} drop off</div>` : "";
      return drop + `<div class="fstage"><div class="fname">${esc(f.label)}</div><div class="fbar-wrap"><div class="fbar" title="${esc(f.label)}: ${fmt("clicks",f.value)} (${fmt("ctr",f.pct_of_top)} of ${esc(c.funnel[0].label)})" style="width:0%;background:${shade}" data-w="${w}">${fmt("clicks",f.value)}</div></div><div class="fstep">${fmt("ctr",f.pct_of_top)} of top</div></div>`;
    }).join("") + "</div>";
    requestAnimationFrame(()=>fwrap.querySelectorAll(".fbar").forEach(b=>b.style.width=b.dataset.w+"%"));
  } else if (fwrap) fwrap.innerHTML = '<div class="empty">Not enough funnel stages in the data.</div>';
  // trend
  const tc = $("#trend-"+key), ts = c.timeseries;
  if (ts && ts.dates){
    const mets = Object.keys(ts.series).filter(m=>ts.series[m].some(v=>v!==null));
    tc.innerHTML = `<h2>Trend over time</h2><p class="sub">${esc(ts.granularity)}ly · pick a metric (one scale per chart)</p><div class="seg" id="seg-${key}">${mets.map((m,i)=>`<button data-m="${m}" class="${i===0?"active":""}">${esc(lab(m))}</button>`).join("")}</div><div class="chart-box" style="height:320px"><canvas id="tc-${key}"></canvas></div>`;
    const ctx = $("#tc-"+key).getContext("2d");
    const grad = ctx.createLinearGradient(0,0,0,320); grad.addColorStop(0, c.color+"33"); grad.addColorStop(1, c.color+"00");
    let curM = mets[0];
    const ch = new Chart(ctx, {type:"line", data:{labels:ts.dates, datasets:[{data:ts.series[mets[0]], borderColor:c.color, backgroundColor:grad, fill:true, borderWidth:2, pointRadius:0, pointHoverRadius:5, cubicInterpolationMode:"monotone", spanGaps:true}]},
      options:{maintainAspectRatio:false, interaction:{mode:"index", intersect:false},
        plugins:{tooltip:{callbacks:{title:it=>new Date(it[0].label).toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"}), label:it=>` ${lab(curM)}: ${fmt(curM, it.raw)}`}}},
        scales:{x:{grid:{display:false}, border:axisOpt, ticks:{maxTicksLimit:10, callback:function(v){return new Date(this.getLabelForValue(v)).toLocaleDateString(undefined,{day:"numeric",month:"short"})}}},
                y:{grid:gridOpt, border:{display:false}, reverse:mets[0]==="position", ticks:{callback:v=>fmt(curM, v)}}}}});
    $("#seg-"+key).onclick = e => { const b=e.target.closest("button"); if(!b) return; [...e.currentTarget.children].forEach(x=>x.classList.toggle("active", x===b));
      curM = b.dataset.m; ch.data.datasets[0].data = ts.series[b.dataset.m]; ch.options.scales.y.reverse = b.dataset.m==="position"; ch.update(); };
  } else tc.innerHTML = '<h2>Trend over time</h2><div class="empty">No dated rows found – upload a daily/weekly export to see trends.</div>';
  // breakdowns
  const bd = $("#bd-"+key);
  if (c.breakdowns.length){
    bd.innerHTML = `<h2>Breakdown</h2><p class="sub">Top items and the full sortable table</p>
      <div class="toolbar"><select id="bsel-${key}">${c.breakdowns.map((b,i)=>`<option value="${i}">By ${esc(b.label)} (${b.row_count})</option>`).join("")}</select>
      <select id="bmet-${key}"></select><input type="search" placeholder="Search…" id="bq-${key}"></div>
      <div class="grid g2"><div class="chart-box" style="height:380px"><canvas id="bc-${key}"></canvas></div><div class="tbl-wrap" id="bt-${key}"></div></div>`;
    let chart, sortCol=null, sortAsc=false;
    const render = () => {
      const b = c.breakdowns[+$("#bsel-"+key).value];
      const metSel = $("#bmet-"+key);
      const mets = b.columns.slice(1);
      if (!metSel.dataset.for || metSel.dataset.for !== String(b.dimension)){ metSel.innerHTML = mets.map(m=>`<option value="${m}" ${m===b.primary?"selected":""}>${esc(lab(m))}</option>`).join(""); metSel.dataset.for=b.dimension; sortCol=null; }
      const m = metSel.value || b.primary, q = $("#bq-"+key).value.toLowerCase();
      let rows = b.rows.filter(r=>String(r[b.dimension]).toLowerCase().includes(q));
      const top = [...rows].filter(r=>r[m]!==null).sort((a,z)=>LOWER.has(m)? a[m]-z[m] : z[m]-a[m]).slice(0,10);
      if (chart) chart.destroy();
      chart = new Chart($("#bc-"+key), {type:"bar", data:{labels:top.map(r=>String(r[b.dimension]).slice(0,38)), datasets:[{data:top.map(r=>r[m]), backgroundColor:c.color, borderRadius:{topRight:4,bottomRight:4}, borderSkipped:"left", barThickness:18}]},
        options:{indexAxis:"y", maintainAspectRatio:false, plugins:{tooltip:{callbacks:{title:it=>top[it[0].dataIndex][b.dimension], label:it=>` ${lab(m)}: ${fmt(m,it.raw)}`}}},
          scales:{x:{grid:gridOpt, border:{display:false}, reverse:m==="position", ticks:{callback:v=>fmt(m,v)}}, y:{grid:{display:false}, border:axisOpt, ticks:{color:"#191919", font:{size:11}}}}}});
      if (sortCol) rows = [...rows].sort((a,z)=>{const x=a[sortCol], y=z[sortCol]; if(x===y) return 0; if(x===null) return 1; if(y===null) return -1; return (x>y?1:-1)*(sortAsc?1:-1);});
      const maxv = Math.max(...rows.map(r=>r[b.primary]||0));
      $("#bt-"+key).innerHTML = `<table><thead><tr>${b.columns.map(col=>`<th data-c="${col}">${esc(b.metric_labels[col]||lab(col))}${sortCol===col?(sortAsc?" ▲":" ▼"):""}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr>${b.columns.map((col,j)=>j===0?`<td title="${esc(r[col])}">${esc(r[col])}</td>`:`<td>${col===b.primary&&maxv?`<span class="bar" style="width:${Math.round((r[col]||0)/maxv*50)}px;background:${c.color}"></span>`:""}${fmt(col,r[col])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
      $("#bt-"+key).querySelectorAll("th").forEach(th=>th.onclick=()=>{ if(sortCol===th.dataset.c) sortAsc=!sortAsc; else {sortCol=th.dataset.c; sortAsc=th.dataset.c===b.dimension;} render(); });
    };
    $("#bsel-"+key).onchange = render; $("#bmet-"+key).onchange = render; $("#bq-"+key).oninput = render;
    render();
  } else bd.innerHTML = '<h2>Breakdown</h2><div class="empty">No campaign / query / page breakdown in the uploads.</div>';
  // opportunities
  if (c.opportunities.length){
    $("#opp-"+key).innerHTML = `<div class="card"><h2>Striking-distance opportunities</h2><p class="sub">Ranking 4–20 with big impressions and below-median CTR: the fastest SEO wins.</p><div class="tbl-wrap"><table><thead><tr><th>${esc(c.opportunities[0].type)}</th><th>Impressions</th><th>Clicks</th><th>CTR</th><th>Position</th></tr></thead><tbody>${c.opportunities.map(o=>`<tr><td title="${esc(o.item)}">${esc(o.item)}</td><td>${fmt("impressions",o.impressions)}</td><td>${fmt("clicks",o.clicks)}</td><td>${fmt("ctr",o.ctr)}</td><td>${fmt("position",o.position)}</td></tr>`).join("")}</tbody></table></div></div>`;
  }
  // images
  if (c.images.length){
    const allCrops = c.images.flatMap(im => im.crops.map(cr => ({...cr, from: im.file})));
    const nEmb = allCrops.filter(x => x.embedded).length, nShot = allCrops.length - nEmb;
    const originals = c.images.filter(im => im.kind !== "embedded");
    let h = `<div class="card"><h2>Ad creatives</h2><p class="sub">${[nEmb ? nEmb + " creatives taken from the images in your Excel sheets" : "", nShot ? nShot + " ads cropped from your screenshots" : ""].filter(Boolean).join(" · ")}${allCrops.length ? ", each with its own numbers. " : ""}Click any image to enlarge.</p>`;
    if (allCrops.length){
      h += `<div class="gallery">` + allCrops.map((cr,i)=>`<div class="shot"><img class="${cr.embedded ? "fit" : ""}" src="${cr.src}" alt="${esc(cr.name)}" data-z="1"><div class="body">${cr.status ? `<span class="st ${/active|live|running/i.test(cr.status) ? "on" : "off"}">${esc(cr.status)}</span>` : ""}<h4>${esc(cr.name)}</h4><div class="mchips">${Object.entries(cr.metrics).map(([k,v])=>`<span class="mchip">${esc(lab(k))} <b>${fmt(k,v)}</b></span>`).join("")}</div>${cr.feedback?`<div class="muted">💡 ${esc(cr.feedback)}</div>`:""}<div class="muted" style="margin-top:6px;font-size:11px">from ${esc(cr.from)}</div></div></div>`).join("") + `</div>` + (originals.length ? `<h3 style="font-size:14px;margin:22px 0 12px">Original uploads</h3>` : "");
    }
    h += originals.map(im=>`<div class="source-shot">${im.src?`<img src="${im.src}" alt="${esc(im.file)}" data-z="1">`:"<div class='empty'>preview unavailable</div>"}<div><h4 style="margin:0 0 6px">${esc(im.file)}</h4><div>${esc(im.summary || "Uploaded image.")}</div>${im.feedback?`<div class="ins info" style="margin-top:10px"><span class="tag t-info">Creative review</span><div>${esc(im.feedback)}</div></div>`:""}${im.crops.length?`<div class="muted" style="margin-top:8px">${im.crops.length} ads cropped from this screenshot</div>`:""}</div></div>`).join("");
    h += "</div>";
    $("#img-"+key).innerHTML = h;
    $("#img-"+key).querySelectorAll("img[data-z]").forEach(img=>img.onclick=()=>zoom(img.src));
  }
}

// ---------------------------------------------------------------- recommendations
function buildRecs(){
  const s = $("#sec-recs");
  const pc = p => p==="High"?"critical":p==="Medium"?"warning":"info";
  s.innerHTML = `<div class="card"><h2>5 expert suggestions</h2><p class="sub">${rec.source==="ai"?"Written by Claude acting as a senior growth-marketing consultant, from the numbers in this report.":"Generated by the rule engine from benchmarks and trends in this report (connect Claude for a consultant-grade review)."} Ordered by expected impact.</p></div>
  <div class="recs">${rec.suggestions.map((x,i)=>`<div class="rec"><div class="num">${i+1}</div><div>
    <h3>${esc(x.title)}</h3>
    <div class="meta"><span class="tag t-${pc(x.priority)}">${esc(x.priority)} priority</span><span class="tag t-info">${esc(x.channel)}</span><span class="tag" style="background:#f2f4f7">${esc(x.effort)}</span></div>
    <div class="ev"><b>Why:</b> ${esc(x.evidence)}</div>
    <ul>${x.actions.map(a=>`<li>${esc(a)}</li>`).join("")}</ul>
    <div class="impact"><b>Expected impact:</b> ${esc(x.expected_impact)}</div></div></div>`).join("")}</div>`;
}

show((location.hash||"#overview").slice(1) in {overview:1, recs:1, ...Object.fromEntries(D.channels.map(c=>[c.key,1]))} ? (location.hash||"#overview").slice(1) : "overview");

// ---------------------------------------------------------------- Excel downloads
(function(){
  const dl = D.downloads || [], box = document.getElementById("downloads");
  if (!dl.length) { box.remove(); return; }
  const online = location.protocol.startsWith("http");
  box.innerHTML = `<h3>⬇ Download the Excel reports</h3><div class="row">
    ${online ? `<a class="zip" href="all-excel.zip" download><i>ZIP</i>Download all (${dl.length} Excel files)</a>` : ""}
    ${dl.map(d => `<a href="${encodeURIComponent(d.file)}" download="${d.file}"><i>XLSX</i>${esc(d.label)}</a>`).join("")}</div>`;
  const b = document.createElement("button");
  b.className = "dlnav"; b.textContent = "⬇ Download Excel";
  b.onclick = () => { window.scrollTo({top: 0, behavior: "smooth"}); box.classList.add("flash"); setTimeout(() => box.classList.remove("flash"), 1600); };
  document.getElementById("nav").appendChild(b);
})();
</script>
</body>
</html>
"""

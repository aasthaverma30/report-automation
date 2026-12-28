# Marketing Report Automation

Upload messy channel reports → get:

1. **One Excel report per channel** (Email, WhatsApp, LinkedIn, GA4, Search Console, Bing, Other): dashboard with KPI tiles, funnel chart, trend charts, breakdowns by campaign/query/page/source with charts, SEO opportunities, creatives sheet, clean data and raw data. All charts are native Excel charts, so you can edit them.
2. **A consolidated Excel**: executive summary, channel comparison charts, funnels, the 5 expert recommendations, one sheet per channel, and every insight in one list.
3. **An interactive web report** (one HTML file, works offline, can be emailed): overview, a tab per channel (funnel, trend with metric switcher, sortable/searchable breakdown tables, creatives gallery), and a tab with the 5 suggestions.
4. **5 expert suggestions**: written by Claude from your numbers when it's connected, from a built-in rule engine otherwise.

LinkedIn has a second drop zone for creatives and ad-set or dashboard screenshots. With Claude connected, the app finds every ad in a dashboard screenshot, crops each one into its own image, reads its metrics, and reviews the creative.

## Run

```powershell
cd "C:\claude  vidoe\report-automation"
uv run python app.py
```

Open http://localhost:8787. To use a different port, set `$env:REPORT_PORT=9000` first.

## Deploy on Vercel

The same code runs on Vercel. There, uploads go from the browser straight into a **private Vercel Blob store**
(no 4.5 MB request limit), each report is built inside one request (up to 5 minutes on the Hobby plan),
and every page and download sits behind a password.

1. On vercel.com: **Add New → Project**, import the GitHub repo `report-automation`. Framework preset: FastAPI
   (detected automatically). Don't deploy yet if it offers, or let the first deploy fail – it needs step 2–3.
2. In the project: **Storage → Create → Blob**, access **Private**, and tick
   **"Add a read-write token env var to this connection"** (adds `BLOB_READ_WRITE_TOKEN`; the app needs it to
   sign the browser's uploads). Connect it to Production and Preview.
3. **Settings → Environment Variables**: add `APP_PASSWORD` (the password everyone uses to open the app).
   Optional: `ANTHROPIC_API_KEY` for Claude features, `MAX_UPLOAD_MB` (default 50).
4. **Deployments → Redeploy**. Open the URL, sign in, upload, generate.

Without `APP_PASSWORD` or the Blob token the deployed app refuses to open and says which one is missing.
Limits: one run must finish within 5 minutes (Hobby) – split very large batches; each file up to `MAX_UPLOAD_MB`.
Locally nothing changes: no password (unless you set `APP_PASSWORD`), files stay in `runs/`.
`tests/vercel_mode_test.py <file.xlsx>` checks the Vercel paths against an in-memory Blob stand-in.

## Connect Claude (optional, for screenshot reading, ad cropping and consultant-grade suggestions)

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

On Windows, download `ant` from https://github.com/anthropics/anthropic-cli/releases, or just set the key:
`$env:ANTHROPIC_API_KEY="sk-ant-..."` before starting the app. The model is `claude-opus-5-6` (needs 30-day data
retention on your org). You can change it with `$env:REPORT_MODEL`. Requests use server-side refusal fallback.

## What "messy" it handles

- Junk/title rows above the header, `#` comment lines (GA4), several tables stacked in one CSV
- UTF-16 tab-separated exports (LinkedIn Campaign Manager), Excel with many sheets, ZIP (Search Console), JSON, PDF tables
- `1,234`, `12.5%`, `₹3.4K`, `1.2M`, `00:01:23`, `-`/`N/A`, "Total" rows, dates as `20261101`, `01/11/2026`, `Nov 1, 2026`
- Column names mapped to standard metrics through a synonym list (`reporter/channels.py`). Unknown columns go to Claude when it's connected.
- Totals don't double count: when the same data comes in several cuts (e.g. GSC Queries + Pages + Dates), the most complete cut wins.
- Formatted report workbooks: several titled tables per sheet, side-by-side tables, KPI blocks ("Total Spend | Total Leads" over a row of values), dates without a year (`01-Jun 09:41`), `18s` durations
- One workbook with a sheet per channel (WhatsApp / Email / LinkedIn Ads / Blog / Website (GA4)) uploaded anywhere: each sheet goes to its own channel; a cross-channel "Overview" table is not double-counted
- The same table uploaded twice (e.g. GA4 export + the GA4 sheet of a combined report) is counted once
- Automatic GA4 events (`first_visit`, `page_view`, `session_start`…) are left out of conversions
- Pictures placed inside Excel sheets (e.g. a "Creative" column with one ad image per row) are pulled out and matched to their row's ad name, status and metrics; they appear as creative cards in the channel's Excel and web report
- `scripts/diagnose.py <file>` shows which columns of a file were recognised and which weren't

## Layout

```
app.py                 FastAPI server + upload API
static/index.html      upload page
reporter/channels.py   channels, metric synonyms, funnels, benchmarks
reporter/parsers.py    messy file → clean tables
reporter/analysis.py   totals, KPIs, funnels, trends, breakdowns, insights
reporter/ai.py         Claude: screenshots + ad cropping, column mapping, suggestions
reporter/suggestions.py rule-based fallback suggestions
reporter/excel.py      per-channel + consolidated workbooks
reporter/webreport.py  interactive HTML report (Chart.js bundled in reporter/vendor)
runs/<id>/             uploads + output for each run
scripts/make_samples.py  messy synthetic sample exports → samples/
scripts/run_samples.py   run the pipeline on samples/ without the UI (--ai to use Claude)
tests/mock_ai_run.py     checks ad cropping with a simulated Claude reply
```

Benchmarks in `channels.py` are rough industry averages; edit them to match your own targets. Cost benchmarks
(CPC, CPL) are in USD and are only applied when the currency is `$`.

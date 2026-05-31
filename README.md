# AWS Weekly Cost Report

A lightweight, semi-automated tool that turns an **AWS Cost Explorer CSV export**
into a polished weekly cost-report email. Download a CSV, run one command, and the
script analyzes the data, builds a formatted HTML report, previews it in your
browser, and (optionally) opens it in Outlook ready to send.

No AWS API keys or IAM permissions required — it works entirely from the CSV you
export by hand, so it's safe to run on any machine.

> **Note on data:** This repository ships with **fake sample data only**
> (`csv_exports/sample_costs.csv`) and one example report. Replace it with your own
> AWS export to generate real reports. Your real billing CSVs and generated reports
> are git-ignored by default — see [.gitignore](.gitignore).

---

## What the report shows

1. **Executive summary** — 2 sentences: weekly change + monthly context
2. **Hero number** — last completed week's total, with % change vs the previous week
3. **Month-to-date** card with a simple full-month estimate (or your AWS forecast)
4. **Anomaly alerts** — only shown when a service exceeds all configured thresholds
5. **Top services** this week — share %, dollar change, bar chart, and monthly trend
6. **Monthly progress** — spending pace indicator + month-over-month comparison
7. **Monthly cost history** with a 3-month average and trend line
8. **Key metrics** — daily burn rate, weekly stability, and biggest movers
9. **Year-to-date by service**, with a year-over-year column when prior-year data exists

See [`reports/report_2026-05-18_to_2026-05-24.html`](reports/report_2026-05-18_to_2026-05-24.html)
for a full example (generated from the sample data).

---

## Folder structure

```
aws-weekly-cost-report/
├── config.py                ← All settings (emails, thresholds, paths)
├── generate_report.py       ← Reads CSV, analyzes data, builds the HTML report
├── send_email.py            ← Generates + previews + sends via Outlook
├── generate_sample_data.py  ← Creates the fake demo CSV (optional helper)
├── README.md                ← You are here
├── csv_exports/             ← Drop your AWS CSV exports here
│   └── sample_costs.csv     ← Fake demo data (safe to delete)
└── reports/                 ← Generated reports are saved here automatically
    └── report_2026-05-18_to_2026-05-24.html
```

---

## Requirements

- **Python 3.10+** (uses modern type-hint syntax like `float | None`)
- **pywin32** — only needed for the Outlook integration in `send_email.py`
  (Windows + desktop Outlook). The report generator itself has **no dependencies**
  beyond the Python standard library.

---

## First-time setup

1. Install Python: https://python.org
2. (Optional, for Outlook sending) install pywin32:
   ```
   pip install pywin32
   ```
3. Open [`config.py`](config.py) and set your recipients in `EMAIL_TO` / `EMAIL_CC`,
   and update `FEEDBACK_LINK` if you want the feedback link in the footer.

### Try it immediately with sample data

The repo already includes fake data, so you can see the output right away:

```
python generate_report.py
```

This reads `csv_exports/sample_costs.csv`, prints a summary, saves an HTML report
to `reports/`, and opens it in your browser. No Outlook or AWS access needed.

To regenerate the sample CSV (deterministic, same numbers every time):

```
python generate_sample_data.py
```

---

## Weekly usage

### Step 1 — Download the CSV (~1 min)

1. Open **AWS Console → Cost Explorer → Cost and usage breakdown**
2. Date range: **last 2 months** (e.g., the 1st of last month → today)
3. Group by: **Service**
4. Granularity: **Daily**
5. Click **Download as CSV** → save it into the `csv_exports/` folder

> Include at least the last **2 full weeks** (for the weekly comparison) and ideally
> the **previous month** too (for month-over-month and trend sections). The tool
> automatically uses the most recently modified CSV in `csv_exports/`.

### Step 2 — Run the script (~10 sec)

```
python send_email.py
```

It will:
1. Ask for the optional AWS Cost Explorer **forecast** amount (press Enter to skip)
2. Generate the report and open a **preview** in your browser
3. Ask how to send

### Step 3 — Review and send (~30 sec)

Choose one:
- **[1] Open in Outlook for review** (recommended) — Outlook opens with the email
  ready; review and hit Send
- **[2] Send immediately via Outlook** — sends after a confirmation prompt
- **[3] Just save** — copy-paste the saved HTML into any email client manually

**Total time: under 3 minutes.**

---

## Configuration (`config.py`)

| Setting | Default | What it does |
|---|---|---|
| `TOP_SERVICES_COUNT` | `5` | Services shown in the top-services chart |
| `ANOMALY_THRESHOLD_PERCENT` | `50` | % increase required to trigger an anomaly alert |
| `ANOMALY_MIN_COST_USD` | `100.00` | Ignore services costing less than this per week |
| `ANOMALY_MIN_INCREASE_USD` | `50.00` | Ignore increases smaller than this (in $) |
| `TOP_CHANGES_COUNT` | `3` | How many "biggest movers" to track |
| `MONTHLY_TREND_THRESHOLD_PERCENT` | `15` | % change between month-halves to flag rising/falling |
| `EXCLUDED_SERVICES` | `["Tax"]` | Services left out of analysis (not actionable) |
| `EMAIL_TO` | placeholders | Recipients — **edit before sending** |
| `EMAIL_CC` | `[]` | CC recipients |
| `FEEDBACK_LINK` | GitHub issues | URL shown in the report footer (set to `""` to hide) |
| `FEEDBACK_EMAIL` | author email | `mailto:` link shown in the footer (set to `""` to hide) |
| `FEEDBACK_TEXT` | example | Lead-in text before the feedback links |

A service is flagged as an **anomaly** only when it meets **all three** thresholds
(min weekly cost **and** min dollar increase **and** min percent increase), which
keeps the alerts meaningful.

---

## Expected CSV format

The script expects the standard AWS Cost Explorer "Cost and usage breakdown" export:

```
"Service","S3($)","EC2-Instances($)", ... ,"Total costs($)"
"Service total", <grand totals per column...>
"2026-01-01", <cost per service...>
"2026-01-02", <cost per service...>
...
```

- Row 1 = headers (`"<Service>($)"` columns, ending in `"Total costs($)"`)
- Row 2 = `"Service total"` (grand totals — automatically skipped)
- Row 3+ = one row per day, dated `YYYY-MM-DD`

Empty cells are treated as `$0.00`.

---

## Report archive

Every run saves a date-stamped file so you build a historical archive over time:

```
reports/report_2026-05-04_to_2026-05-10.html
reports/report_2026-05-11_to_2026-05-17.html
reports/report_2026-05-18_to_2026-05-24.html
```

The filename always reflects the **last completed Monday–Sunday week**.

---

## Troubleshooting

**"No CSV files found"**
→ Make sure you saved the CSV into the `csv_exports/` folder.

**"pywin32 not installed"**
→ Run `pip install pywin32` (only needed for Outlook). Or use option **[3]** to
copy-paste the saved HTML manually.

**"Outlook error"**
→ Make sure the desktop Outlook app is open and running before you run the script.

**`UnicodeEncodeError` in the console (Windows)**
→ The report still saves fine; only the console print fails on some Windows
codepages. Run with UTF-8 output:
```
set PYTHONIOENCODING=utf-8   &  python send_email.py
```
(PowerShell: `$env:PYTHONIOENCODING="utf-8"; python send_email.py`)

**Numbers look wrong**
→ Ensure the CSV covers at least 2 weeks. The tool needs the current week **and**
the previous week for comparison; for month-over-month, include last month too.

---

## How it works (high level)

`generate_report.py` is pure-Python analysis with no external services:

1. Finds the most recent CSV in `csv_exports/`
2. Parses daily per-service costs
3. Computes the last completed week, MTD, prior-month MTD, monthly history, burn
   rate, stability, anomalies, and top movers
4. Renders an inline-styled HTML email (works in most email clients)
5. Saves it to `reports/` and opens a browser preview

`send_email.py` wraps that with an optional forecast prompt and Outlook delivery.

---

## License

[MIT](LICENSE)

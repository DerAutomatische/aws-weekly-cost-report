"""
generate_sample_data.py — Create a fake AWS Cost Explorer CSV for demos/testing.

This produces a file in csv_exports/ that matches the exact format the real
AWS Cost Explorer "Cost and usage breakdown" export uses, but with entirely
made-up numbers. Use it to try the tool without any real billing data.

Usage:
    python generate_sample_data.py

The numbers are generated deterministically (fixed seed), so re-running it
produces the same file every time.
"""

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

CSV_DIR = Path(__file__).parent / "csv_exports"

# Date range for the sample data. Spanning two years lets the report show
# year-over-year (YoY) comparisons in the YTD table.
START = date(2025, 1, 1)
END = date(2026, 5, 31)

# Generic AWS services with a rough monthly baseline (USD) and daily volatility.
# (service_name, monthly_baseline, daily_noise_fraction)
SERVICES = [
    ("EC2-Instances",                300, 0.15),
    ("S3",                           260, 0.10),
    ("EC2-Other",                    140, 0.20),
    ("Relational Database Service",  120, 0.12),
    ("CloudWatch",                    70, 0.18),
    ("Lambda",                        45, 0.30),
    ("VPC",                           38, 0.08),
    ("Data Transfer",                 32, 0.25),
    ("Route 53",                      18, 0.05),
    ("CloudFront",                    16, 0.22),
    ("Key Management Service",        10, 0.10),
    ("Secrets Manager",                8, 0.10),
    ("CloudTrail",                    14, 0.15),
]

# "Tax" is handled specially: it lands once a month as a lump sum.
TAX_MONTHLY = 380.0


def daily_amount(rng, baseline_monthly, noise_frac, day_index, weekday):
    """Synthesize one service's cost for one day."""
    daily = baseline_monthly / 30.0

    # Gentle upward trend over time (~25% growth across the full range).
    trend = 1.0 + 0.00045 * day_index

    # Mild weekly seasonality: a little lower on weekends.
    season = 0.85 if weekday >= 5 else 1.0

    # Random daily noise.
    noise = 1.0 + rng.uniform(-noise_frac, noise_frac)

    return max(0.0, daily * trend * season * noise)


def build_rows():
    rng = random.Random(42)  # fixed seed → reproducible output
    service_names = [s[0] for s in SERVICES] + ["Tax"]

    days = (END - START).days + 1
    dates = [START + timedelta(days=i) for i in range(days)]

    # Inject a couple of obvious anomalies so the report's anomaly + "biggest
    # mover" sections have something to show.
    anomaly_days = {
        date(2026, 5, 20): ("EC2-Instances", 2.4),   # spike
        date(2026, 5, 21): ("EC2-Instances", 2.2),
        date(2026, 3, 12): ("Data Transfer", 3.0),
    }

    daily_rows = []
    for i, d in enumerate(dates):
        row = {}
        for name, baseline, noise in SERVICES:
            amt = daily_amount(rng, baseline, noise, i, d.weekday())
            if d in anomaly_days and anomaly_days[d][0] == name:
                amt *= anomaly_days[d][1]
            row[name] = amt

        # Tax: charged on the 3rd of each month as a single lump.
        row["Tax"] = TAX_MONTHLY if d.day == 3 else 0.0

        daily_rows.append((d, row))

    return service_names, daily_rows


def main():
    CSV_DIR.mkdir(exist_ok=True)
    service_names, daily_rows = build_rows()

    # Column totals across the whole period (the "Service total" row).
    totals = {name: 0.0 for name in service_names}
    for _, row in daily_rows:
        for name in service_names:
            totals[name] += row.get(name, 0.0)
    grand_total = sum(totals.values())

    out_path = CSV_DIR / "sample_costs.csv"
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)

        # Header row: "Service", "<name>($)" ..., "Total costs($)"
        header = ["Service"] + [f"{n}($)" for n in service_names] + ["Total costs($)"]
        writer.writerow(header)

        # "Service total" row (the generator skips this when reading).
        total_row = ["Service total"] + [f"{totals[n]:.10f}" for n in service_names] + [f"{grand_total:.10f}"]
        writer.writerow(total_row)

        # One row per day.
        for d, row in daily_rows:
            day_total = sum(row.get(n, 0.0) for n in service_names)
            values = [(f"{row[n]:.10f}" if row.get(n, 0.0) else "") for n in service_names]
            writer.writerow([d.strftime("%Y-%m-%d")] + values + [f"{day_total:.10f}"])

    print(f"Wrote {out_path}")
    print(f"  {len(service_names)} services, {len(daily_rows)} days "
          f"({daily_rows[0][0]} to {daily_rows[-1][0]})")
    print(f"  Total (fake): ${grand_total:,.2f}")


if __name__ == "__main__":
    main()

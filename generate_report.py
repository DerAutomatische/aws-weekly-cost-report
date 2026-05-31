"""
generate_report.py — Main report generator.
Reads a CSV from csv_exports/, analyzes it, and saves an HTML report to reports/.

Usage:
    python generate_report.py

The script:
1. Finds the most recent CSV in csv_exports/
2. Calculates weekly comparison, MTD, month-over-month, anomalies
3. Generates a formatted HTML email
4. Saves it to reports/ with a date-stamped filename
5. Opens the preview in your browser
"""

import csv
import sys
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from config import (
    CSV_DIR, REPORTS_DIR,
    TOP_SERVICES_COUNT, ANOMALY_THRESHOLD_PERCENT,
    ANOMALY_MIN_COST_USD, ANOMALY_MIN_INCREASE_USD,
    TOP_CHANGES_COUNT, MONTHLY_TREND_THRESHOLD_PERCENT,
    EXCLUDED_SERVICES, FEEDBACK_LINK, FEEDBACK_EMAIL, FEEDBACK_TEXT,
)


# =========================================================================
# CSV READING
# =========================================================================

def find_latest_csv() -> Path:
    """Find the most recent .csv file in the csv_exports folder."""
    CSV_DIR.mkdir(exist_ok=True)
    csv_files = sorted(CSV_DIR.glob("*.csv"), key=lambda f: f.stat().st_mtime, reverse=True)

    if not csv_files:
        print(f"  ERROR: No CSV files found in {CSV_DIR}/")
        print(f"  Download a CSV from AWS Cost Explorer and place it there.")
        sys.exit(1)

    if len(csv_files) > 1:
        print(f"  Found {len(csv_files)} CSVs — using most recent: {csv_files[0].name}")

    return csv_files[0]


def read_cost_csv(filepath: Path) -> dict:
    """
    Parse the AWS Cost Explorer CSV export.

    Expected format:
        Row 1: Headers — "Service", "S3($)", "CloudTrail($)", ..., "Total costs($)"
        Row 2: "Service total" — grand totals (skipped)
        Row 3+: Daily rows — "2026-02-08", cost per service

    Returns:
        {"services": [...], "daily": {"2026-02-08": {"S3": 117.83, ...}, ...}}
    """
    with open(filepath, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        headers = next(reader)

        # Parse service names: "S3($)" -> "S3"
        services = [h.replace("($)", "").strip() for h in headers[1:-1]]

        rows = list(reader)
        daily = {}
        for row in rows[1:]:  # Skip "Service total" row
            date_str = row[0]
            day_costs = {}
            for i, service in enumerate(services):
                value = row[i + 1]
                day_costs[service] = float(value) if value else 0.0
            daily[date_str] = day_costs

        return {"services": services, "daily": daily}


# =========================================================================
# DATE CALCULATIONS
# =========================================================================

def get_last_completed_week(today: datetime) -> tuple:
    """
    Returns (monday_date, sunday_date) of the last fully completed Mon-Sun week.
    If today is Monday-Saturday, returns the previous Mon-Sun.
    If today is Sunday, returns the Mon-Sun BEFORE this one.
    """
    days_since_sunday = (today.weekday() + 1) % 7
    if days_since_sunday == 0:
        last_sunday = (today - timedelta(days=7)).date()
    else:
        last_sunday = (today - timedelta(days=days_since_sunday)).date()
    last_monday = last_sunday - timedelta(days=6)
    return last_monday, last_sunday


def calculate_date_ranges(daily_dates: list, today: datetime = None) -> dict:
    """
    Calculate all date ranges needed for the report.

    Returns a dict with:
        weeks: list of 4 weeks [{label, dates}], index 0 = last week
        last_week_label: "Feb 16 - Feb 22, 2026"
        mtd_dates: dates from 1st of month to today
        prev_month_mtd_dates: same number of days in previous month
        prev_month_all_dates: full previous month
        month_name, prev_month_name, days_elapsed, days_in_month
    """
    if today is None:
        today = datetime.now()

    last_monday, last_sunday = get_last_completed_week(today)

    # Build 4 weeks of data (for trend)
    weeks = []
    for i in range(4):
        mon = last_monday - timedelta(days=7 * i)
        sun = mon + timedelta(days=6)
        week_dates = [d for d in daily_dates
                      if mon <= datetime.strptime(d, "%Y-%m-%d").date() <= sun]
        weeks.append({"label": mon.strftime("%b %d"), "dates": week_dates})

    # Month-to-date: up to the last day of the reported week (Sunday)
    # This ensures the report is consistent regardless of when you run it
    report_date = last_sunday  # This is a date object
    report_day = report_date.day

    first_of_month = report_date.replace(day=1)
    mtd_dates = [d for d in daily_dates
                 if first_of_month <= datetime.strptime(d, "%Y-%m-%d").date() <= report_date]

    # Previous month: same number of days as report_date.day
    if report_date.month == 1:
        prev_month_first = report_date.replace(year=report_date.year - 1, month=12, day=1)
    else:
        prev_month_first = report_date.replace(month=report_date.month - 1, day=1)

    prev_month_same_day = prev_month_first.replace(day=min(report_day, 28))
    prev_month_mtd_dates = [d for d in daily_dates
                            if prev_month_first <= datetime.strptime(d, "%Y-%m-%d").date() <= prev_month_same_day]

    # Previous month: full month
    if report_date.month > 1:
        prev_month_last = (first_of_month - timedelta(days=1))
    else:
        prev_month_last = report_date.replace(year=report_date.year - 1, month=12, day=31)
    prev_month_all_dates = [d for d in daily_dates
                            if prev_month_first <= datetime.strptime(d, "%Y-%m-%d").date() <= prev_month_last]

    # Days in the month of the report date
    if report_date.month == 12:
        days_in_month = 31
    else:
        days_in_month = (report_date.replace(month=report_date.month + 1, day=1) - first_of_month).days

    # Historical months: find all complete months in the data
    # Plus current month (partial)
    from collections import defaultdict
    months_in_data = defaultdict(list)
    for d in daily_dates:
        months_in_data[d[:7]].append(d)  # Group by "YYYY-MM"
    
    monthly_history = []
    for month_key in sorted(months_in_data.keys()):
        month_dates = months_in_data[month_key]
        year, mon = int(month_key[:4]), int(month_key[5:7])
        month_dt = datetime(year, mon, 1)
        
        # Calculate days in this month
        if mon == 12:
            dim = 31
        else:
            dim = (datetime(year, mon + 1, 1) - month_dt).days
        
        is_current = (month_key == today.strftime("%Y-%m"))
        is_complete = len(month_dates) >= dim
        
        monthly_history.append({
            "key": month_key,
            "name": month_dt.strftime("%B %Y"),
            "short_name": month_dt.strftime("%b %Y"),
            "dates": month_dates,
            "days_in_month": dim,
            "days_covered": len(month_dates),
            "is_current": is_current,
            "is_complete": is_complete,
        })

    return {
        "weeks": weeks,
        "last_week_label": f"{last_monday.strftime('%b %d')} \u2013 {last_sunday.strftime('%b %d, %Y')}",
        "last_week_file_label": f"{last_monday.strftime('%Y-%m-%d')}_to_{last_sunday.strftime('%Y-%m-%d')}",
        "mtd_dates": mtd_dates,
        "prev_month_mtd_dates": prev_month_mtd_dates,
        "prev_month_all_dates": prev_month_all_dates,
        "month_name": report_date.strftime("%B %Y"),
        "prev_month_name": prev_month_first.strftime("%B %Y"),
        "days_elapsed": report_day,
        "days_in_month": days_in_month,
        "monthly_history": monthly_history,
    }


# =========================================================================
# ANALYSIS
# =========================================================================

def sum_costs(daily: dict, dates: list, services: list) -> dict:
    """Sum costs per service across a list of dates."""
    return {
        service: sum(daily.get(d, {}).get(service, 0.0) for d in dates)
        for service in services
    }


def percent_change(current: float, previous: float) -> tuple:
    """
    Calculate percentage change.
    Returns (pct_value, formatted_string) e.g. (12.5, "↑ 12.5%")
    """
    if previous == 0:
        if current == 0:
            return 0.0, "\u2192 0%"
        return 100.0, "\u2191 new"
    pct = ((current - previous) / previous) * 100
    if pct > 0:
        return pct, f"\u2191 {pct:.1f}%"
    elif pct < 0:
        return pct, f"\u2193 {abs(pct):.1f}%"
    return 0.0, "\u2192 0%"


def detect_anomalies(current_costs: dict, previous_costs: dict) -> list:
    """
    Find services with unusually large cost increases.
    A service must meet ALL three conditions:
      1. Current cost >= ANOMALY_MIN_COST_USD
      2. Dollar increase >= ANOMALY_MIN_INCREASE_USD
      3. Percentage increase >= ANOMALY_THRESHOLD_PERCENT
    """
    anomalies = []
    for service, cost in current_costs.items():
        if service in EXCLUDED_SERVICES:
            continue
        if cost < ANOMALY_MIN_COST_USD:
            continue
        prev_cost = previous_costs.get(service, 0.0)
        dollar_increase = cost - prev_cost
        if dollar_increase < ANOMALY_MIN_INCREASE_USD:
            continue
        pct, arrow = percent_change(cost, prev_cost)
        if pct > ANOMALY_THRESHOLD_PERCENT:
            anomalies.append({
                "service": service,
                "current": cost,
                "previous": prev_cost,
                "increase": dollar_increase,
                "pct": pct,
                "arrow": arrow,
            })
    anomalies.sort(key=lambda x: x["increase"], reverse=True)
    return anomalies


def get_top_changes(current_costs: dict, previous_costs: dict) -> list:
    """
    Find the services with the biggest absolute dollar change (up or down).
    Ignores services where both weeks are under $10.
    """
    changes = []
    for service, cost in current_costs.items():
        if service in EXCLUDED_SERVICES:
            continue
        prev_cost = previous_costs.get(service, 0.0)
        if cost < 10 and prev_cost < 10:
            continue
        dollar_change = cost - prev_cost
        _, arrow = percent_change(cost, prev_cost)
        changes.append({
            "service": service,
            "current": cost,
            "previous": prev_cost,
            "dollar_change": dollar_change,
            "arrow": arrow,
        })
    changes.sort(key=lambda x: abs(x["dollar_change"]), reverse=True)
    return changes[:TOP_CHANGES_COUNT]


def get_monthly_trend(daily: dict, mtd_dates: list, service: str) -> tuple:
    """
    Is this service trending up, down, or stable over the current month?
    Compares daily average of first half vs second half of MTD.
    Returns ("rising"/"falling"/"stable", arrow_symbol)
    """
    if len(mtd_dates) < 4:
        return "stable", "\u2192"

    mid = len(mtd_dates) // 2
    first_half = mtd_dates[:mid]
    second_half = mtd_dates[mid:]

    avg_first = sum(daily.get(d, {}).get(service, 0.0) for d in first_half) / len(first_half)
    avg_second = sum(daily.get(d, {}).get(service, 0.0) for d in second_half) / len(second_half)

    if avg_first == 0 and avg_second == 0:
        return "stable", "\u2192"
    if avg_first == 0:
        return "rising", "\u2197"

    pct = ((avg_second - avg_first) / avg_first) * 100
    if pct > MONTHLY_TREND_THRESHOLD_PERCENT:
        return "rising", "\u2197"
    elif pct < -MONTHLY_TREND_THRESHOLD_PERCENT:
        return "falling", "\u2198"
    return "stable", "\u2192"


def calculate_daily_burn(daily: dict, mtd_dates: list, prev_month_dates: list, services: list) -> dict:
    """
    Calculate daily burn rate for current and previous month.
    Returns {"current": X.XX, "previous": Y.YY, "change_pct": Z, "arrow": "↑ 5.2%"}
    """
    current_total = sum(sum(daily.get(d, {}).get(s, 0.0) for s in services) for d in mtd_dates)
    current_burn = current_total / len(mtd_dates) if mtd_dates else 0

    prev_total = sum(sum(daily.get(d, {}).get(s, 0.0) for s in services) for d in prev_month_dates)
    prev_burn = prev_total / len(prev_month_dates) if prev_month_dates else 0

    _, arrow = percent_change(current_burn, prev_burn)
    return {"current": current_burn, "previous": prev_burn, "arrow": arrow}


def calculate_weekly_stability(week_totals: list) -> dict:
    """
    Measure how volatile weekly costs are.
    Uses coefficient of variation (std dev / mean).
    Returns {"level": "stable"/"moderate"/"volatile", "symbol": "...", "detail": "..."}
    """
    totals = [w for w in week_totals if w > 0]
    if len(totals) < 2:
        return {"level": "stable", "symbol": "\u2713", "color": "#2e7d32", "detail": "Not enough data"}

    mean = sum(totals) / len(totals)
    variance = sum((t - mean) ** 2 for t in totals) / len(totals)
    std_dev = variance ** 0.5
    cv = (std_dev / mean) * 100 if mean > 0 else 0

    low = min(totals)
    high = max(totals)

    if cv < 15:
        return {"level": "Stable", "symbol": "\u2713", "color": "#2e7d32",
                "detail": f"Weekly costs range ${low:,.0f}\u2013${high:,.0f}"}
    elif cv < 35:
        return {"level": "Moderate", "symbol": "\u25cb", "color": "#ef6c00",
                "detail": f"Weekly costs range ${low:,.0f}\u2013${high:,.0f}"}
    else:
        return {"level": "Volatile", "symbol": "\u26a0", "color": "#c62828",
                "detail": f"Weekly costs range ${low:,.0f}\u2013${high:,.0f}"}


def find_top_growing_services(monthly_history: list, daily: dict, services: list, n: int = 3) -> list:
    """
    Find the services with the largest cost increase between the last 2 complete months.
    Returns a list of up to n services sorted by absolute dollar growth.
    """
    completed = [m for m in monthly_history if m["is_complete"]]
    if len(completed) < 2:
        return []

    older = completed[-2]
    newer = completed[-1]
    older_days = len(older["dates"])
    newer_days = len(newer["dates"])

    growth = []
    for s in services:
        if s in EXCLUDED_SERVICES:
            continue
        old_total = sum(daily.get(d, {}).get(s, 0.0) for d in older["dates"])
        new_total = sum(daily.get(d, {}).get(s, 0.0) for d in newer["dates"])

        # Use daily averages for fair comparison across different month lengths
        old_daily = old_total / older_days if older_days > 0 else 0
        new_daily = new_total / newer_days if newer_days > 0 else 0

        # Normalize to 30-day month for display
        old_normalized = old_daily * 30
        new_normalized = new_daily * 30
        dollar_growth = new_normalized - old_normalized

        if old_total < 10 and new_total < 10:
            continue
        if old_normalized > 0:
            pct = ((new_normalized - old_normalized) / old_normalized) * 100
        elif new_normalized > 0:
            pct = 100.0
        else:
            pct = 0
        growth.append({
            "service": s, "old_cost": old_total, "new_cost": new_total,
            "dollar_growth": dollar_growth, "growth_pct": pct,
            "old_month": older["short_name"], "new_month": newer["short_name"],
        })

    if not growth:
        return []

    growth.sort(key=lambda x: abs(x["dollar_growth"]), reverse=True)
    return growth[:n]


# =========================================================================
# EXECUTIVE SUMMARY
# =========================================================================

def build_executive_summary(
    last_week_total: float,
    prev_week_total: float,
    mtd_total: float,
    prev_month_mtd_total: float,
    top_changes: list,
    month_name: str,
    prev_month_name: str,
) -> str:
    """Generate a 2-sentence executive summary."""
    _, week_arrow = percent_change(last_week_total, prev_week_total)
    _, month_arrow = percent_change(mtd_total, prev_month_mtd_total)

    # Sentence 1: weekly
    if "\u2191" in week_arrow:
        s1 = f"This week\u2019s spend was ${last_week_total:,.0f}, up {week_arrow.split()[1]} from last week (${prev_week_total:,.0f})."
    elif "\u2193" in week_arrow:
        s1 = f"This week\u2019s spend was ${last_week_total:,.0f}, down {week_arrow.split()[1]} from last week (${prev_week_total:,.0f})."
    else:
        s1 = f"This week\u2019s spend was ${last_week_total:,.0f}, flat compared to last week."

    # Sentence 2: monthly + driver
    driver = ""
    if top_changes:
        tc = top_changes[0]
        direction = "+" if tc["dollar_change"] > 0 else "-"
        driver = f" Biggest mover: {tc['service']} ({direction}${abs(tc['dollar_change']):,.0f})."

    # Extract just the month name (e.g., "February" from "February 2026")
    current_month = month_name.split()[0]
    prev_month = prev_month_name.split()[0]

    if "\u2191" in month_arrow:
        s2 = f"{current_month} is tracking {month_arrow.split()[1]} above {prev_month}.{driver}"
    elif "\u2193" in month_arrow:
        s2 = f"{current_month} is tracking {month_arrow.split()[1]} below {prev_month}.{driver}"
    else:
        s2 = f"{current_month} is tracking in line with {prev_month}.{driver}"

    return f"{s1} {s2}"


# =========================================================================
# YTD SUMMARY
# =========================================================================

def build_ytd_section(
    monthly_history: list,
    daily_data: dict,
    services: list,
) -> str:
    """Build a per-service YTD cost table for the current year, with optional YoY column."""
    if not monthly_history:
        return ""

    current_year = int(sorted(mh["key"] for mh in monthly_history)[-1][:4])
    last_year = current_year - 1

    # Collect dates for the current year and track which months are covered
    ytd_dates = []
    ytd_month_keys = set()
    for mh in monthly_history:
        if mh["key"].startswith(str(current_year)):
            ytd_dates.extend(mh["dates"])
            ytd_month_keys.add(mh["key"][5:7])

    if not ytd_dates:
        return ""

    # Collect last year's dates for the same months (apples-to-apples comparison)
    ly_dates = []
    for mh in monthly_history:
        if mh["key"].startswith(str(last_year)) and mh["key"][5:7] in ytd_month_keys and mh["is_complete"]:
            ly_dates.extend(mh["dates"])

    has_last_year = bool(ly_dates)

    # Sum costs per service for YTD and last year
    ytd_costs = {}
    ly_costs = {}
    for service in services:
        if service in EXCLUDED_SERVICES:
            continue
        ytd_total = sum(daily_data.get(d, {}).get(service, 0.0) for d in ytd_dates)
        if ytd_total >= 1.0:
            ytd_costs[service] = ytd_total
        if has_last_year:
            ly_total = sum(daily_data.get(d, {}).get(service, 0.0) for d in ly_dates)
            if ly_total >= 1.0:
                ly_costs[service] = ly_total

    if not ytd_costs:
        return ""

    sorted_services = sorted(ytd_costs.items(), key=lambda x: x[1], reverse=True)
    ytd_grand_total = sum(ytd_costs.values())
    ly_grand_total = sum(ly_costs.values()) if ly_costs else 0

    # Build period label e.g. "Jan–Apr 2026"
    sorted_months = sorted((mh for mh in monthly_history if mh["key"].startswith(str(current_year))), key=lambda m: m["key"])
    if sorted_months:
        first_short = sorted_months[0]["short_name"].split()[0]
        last_short = sorted_months[-1]["short_name"].split()[0]
        period = f"{first_short}–{last_short} {current_year}" if first_short != last_short else sorted_months[0]["short_name"]
    else:
        period = str(current_year)

    rows = ""
    for service, cost in sorted_services:
        share = (cost / ytd_grand_total * 100) if ytd_grand_total > 0 else 0

        ly_cells = ""
        if has_last_year:
            ly_cost = ly_costs.get(service, 0.0)
            if ly_cost > 0:
                _, arrow = percent_change(cost, ly_cost)
                arrow_color = "#c62828" if "↑" in arrow else "#2e7d32" if "↓" in arrow else "#888"
                ly_cells = (
                    f'<td style="padding:4px 8px;font-size:11px;text-align:right;color:{arrow_color};font-weight:600;">{arrow}</td>'
                    f'<td style="padding:4px 8px;font-size:11px;text-align:right;color:#999;">${ly_cost:,.0f}</td>'
                )
            else:
                ly_cells = (
                    '<td style="padding:4px 8px;text-align:right;"></td>'
                    '<td style="padding:4px 8px;font-size:11px;text-align:right;color:#bbb;">—</td>'
                )

        rows += (
            f'<tr style="border-bottom:1px solid #f5f5f5;">'
            f'<td style="padding:4px 8px;font-size:12px;color:#333;font-weight:600;">{service}</td>'
            f'<td style="padding:4px 8px;font-size:12px;text-align:right;font-weight:700;color:#222;">${cost:,.0f}</td>'
            f'<td style="padding:4px 8px;font-size:11px;text-align:right;color:#999;">{share:.0f}%</td>'
            f'{ly_cells}</tr>'
        )

    ytd_ly_footer = ""
    if has_last_year and ly_grand_total > 0:
        _, ytd_arrow = percent_change(ytd_grand_total, ly_grand_total)
        ytd_arrow_color = "#c62828" if "↑" in ytd_arrow else "#2e7d32" if "↓" in ytd_arrow else "#888"
        ytd_ly_footer = (
            f'<td></td>'
            f'<td style="padding:6px 8px;font-size:13px;font-weight:700;text-align:right;color:{ytd_arrow_color};">{ytd_arrow}</td>'
            f'<td style="padding:6px 8px;font-size:12px;font-weight:700;text-align:right;color:#555;">${ly_grand_total:,.0f}</td>'
        )

    header_cols = (
        f'<th style="padding:4px 8px;font-size:10px;text-transform:uppercase;color:#aaa;text-align:right;">{current_year}</th>'
        f'<th style="padding:4px 8px;font-size:10px;text-transform:uppercase;color:#aaa;text-align:right;">%</th>'
    )
    if has_last_year:
        header_cols += (
            f'<th style="padding:4px 8px;font-size:10px;text-transform:uppercase;color:#aaa;text-align:right;">vs {last_year}</th>'
            f'<th style="padding:4px 8px;font-size:10px;text-transform:uppercase;color:#aaa;text-align:right;">{last_year}</th>'
        )

    return (
        f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:14px 16px;margin:0 0 20px 0;">'
        f'<p style="margin:0 0 2px 0;font-size:14px;font-weight:700;color:#222;">YTD by Service — {current_year}</p>'
        f'<p style="margin:0 0 10px 0;font-size:11px;color:#999;">{period}</p>'
        f'<table style="width:100%;border-collapse:collapse;">'
        f'<thead><tr style="border-bottom:2px solid #eee;">'
        f'<th style="padding:4px 8px;font-size:10px;text-transform:uppercase;color:#aaa;text-align:left;">Service</th>'
        f'{header_cols}</tr></thead>'
        f'<tbody>{rows}</tbody>'
        f'<tfoot><tr style="background:#f7f7f7;border-top:2px solid #ddd;">'
        f'<td style="padding:6px 8px;font-size:13px;font-weight:700;color:#111;">Total</td>'
        f'<td style="padding:6px 8px;font-size:14px;font-weight:800;color:#111;text-align:right;">${ytd_grand_total:,.0f}</td>'
        f'{ytd_ly_footer}</tr></tfoot></table>'
        f'</div>'
    )


# =========================================================================
# HTML EMAIL BUILDER
# =========================================================================

def build_html_report(
    date_info: dict,
    last_week_costs: dict,
    prev_week_costs: dict,
    mtd_total: float,
    prev_month_mtd_total: float,
    prev_month_full_total: float,
    anomalies: list,
    top_changes: list,
    daily_data: dict,
    mtd_dates: list,
    monthly_totals: list,
    daily_burn: dict,
    stability: dict,
    top_growers: list,
    service_mtd_costs: dict,
    service_prev_mtd_costs: dict,
    service_prev_full_costs: dict,
    services: list,
    aws_forecast: float | None = None,
) -> str:
    """Build the complete HTML email report."""

    last_week_total = sum(last_week_costs.values())
    prev_week_total = sum(prev_week_costs.values())
    _, week_change = percent_change(last_week_total, prev_week_total)

    days_elapsed = max(date_info["days_elapsed"], 1)
    estimated_month = (mtd_total / days_elapsed) * date_info["days_in_month"]

    # Executive summary
    summary = build_executive_summary(
        last_week_total, prev_week_total,
        mtd_total, prev_month_mtd_total,
        top_changes,
        date_info["month_name"], date_info["prev_month_name"],
    )

    header_color = "#c62828" if "\u2191" in week_change else "#2e7d32" if "\u2193" in week_change else "#555"

    # --- Week straddle detection ---
    week_dates = date_info["weeks"][0]["dates"]
    week_month_keys = sorted(set(d[:7] for d in week_dates))
    straddle_html = ""
    if len(week_month_keys) == 2:
        m0_dates = [d for d in week_dates if d.startswith(week_month_keys[0])]
        m1_dates = [d for d in week_dates if d.startswith(week_month_keys[1])]
        m0_total = sum(sum(daily_data.get(d, {}).values()) for d in m0_dates)
        m1_total = sum(sum(daily_data.get(d, {}).values()) for d in m1_dates)
        m0_first = datetime.strptime(m0_dates[0], "%Y-%m-%d")
        m0_last  = datetime.strptime(m0_dates[-1], "%Y-%m-%d")
        m1_first = datetime.strptime(m1_dates[0], "%Y-%m-%d")
        m1_last  = datetime.strptime(m1_dates[-1], "%Y-%m-%d")
        m0_label = f"{m0_first.strftime('%B')} ({m0_first.strftime('%b')} {m0_first.day}\u2013{m0_last.day})"
        m1_label = f"{m1_first.strftime('%B')} ({m1_first.strftime('%b')} {m1_first.day}\u2013{m1_last.day})"
        straddle_html = (
            f'<div style="display:inline-block;text-align:left;margin-top:10px;'
            f'background:#f7f7f7;border-radius:6px;padding:8px 18px;">'
            f'<p style="margin:2px 0;font-size:12px;color:#666;">'
            f'<span style="color:#bbb;font-family:monospace;">\u251c\u2500</span>&nbsp;'
            f'{m0_label}&nbsp;&nbsp;<strong style="color:#222;">${m0_total:,.0f}</strong></p>'
            f'<p style="margin:2px 0;font-size:12px;color:#666;">'
            f'<span style="color:#bbb;font-family:monospace;">\u2514\u2500</span>&nbsp;'
            f'{m1_label}&nbsp;&nbsp;<strong style="color:#222;">${m1_total:,.0f}</strong></p>'
            f'</div>'
        )

    # Sort and filter services
    sorted_services = sorted(last_week_costs.items(), key=lambda x: x[1], reverse=True)
    sorted_services = [(s, c) for s, c in sorted_services if c > 0.01 and s not in EXCLUDED_SERVICES]
    top_services = sorted_services[:TOP_SERVICES_COUNT]

    # --- Anomaly banner ---
    anomaly_html = ""
    if anomalies:
        rows = "".join(
            f'<tr>'
            f'<td style="padding:4px 8px;font-size:13px;font-weight:600;">{a["service"]}</td>'
            f'<td style="padding:4px 8px;font-size:13px;text-align:right;">${a["current"]:,.0f}</td>'
            f'<td style="padding:4px 8px;font-size:13px;text-align:right;color:#777;">${a["previous"]:,.0f}</td>'
            f'<td style="padding:4px 8px;font-size:13px;text-align:right;color:#c62828;font-weight:600;">\u2191 +${a["increase"]:,.0f}</td>'
            f'</tr>'
            for a in anomalies[:3]
        )
        anomaly_html = (
            f'<div style="background:#fff3e0;border-left:4px solid #ff9800;padding:12px 16px;margin:0 0 20px 0;border-radius:4px;">'
            f'<p style="margin:0 0 8px 0;font-weight:600;color:#bf360c;font-size:13px;">\u26a0 Cost Anomalies (vs last week)</p>'
            f'<table style="width:100%;font-size:12px;border-collapse:collapse;">'
            f'<tr style="color:#999;font-size:11px;"><td style="padding:2px 8px;">Service</td>'
            f'<td style="padding:2px 8px;text-align:right;">This wk</td>'
            f'<td style="padding:2px 8px;text-align:right;">Last wk</td>'
            f'<td style="padding:2px 8px;text-align:right;">Change</td></tr>'
            f'{rows}</table></div>'
        )

    # --- Service chart: simplified per UX rec #2 ---
    # One primary number per row, delta as a small inline badge
    max_cost = max(c for _, c in top_services) if top_services else 1

    service_rows = ""
    for service, cost in top_services:
        prev_cost = prev_week_costs.get(service, 0.0)
        dollar_change = cost - prev_cost
        _, change_arrow = percent_change(cost, prev_cost)

        bar_width = max(int((cost / max_cost) * 100), 3) if max_cost > 0 else 3
        prev_width = max(int((prev_cost / max_cost) * 100), 3) if max_cost > 0 and prev_cost > 0 else 0
        share = (cost / last_week_total * 100) if last_week_total > 0 else 0
        trend_label, trend_sym = get_monthly_trend(daily_data, mtd_dates, service)
        trend_color = "#c62828" if trend_label == "rising" else "#2e7d32" if trend_label == "falling" else "#888"

        # Delta badge: compact, doesn't compete with primary number
        sign = "+" if dollar_change > 0 else ""
        if dollar_change > 0:
            badge_bg, badge_text = "#fce4ec", "#c62828"
        elif dollar_change < 0:
            badge_bg, badge_text = "#e8f5e9", "#2e7d32"
        else:
            badge_bg, badge_text = "#f5f5f5", "#888"

        badge = (
            f'<span style="display:inline-block;background:{badge_bg};color:{badge_text};'
            f'font-size:10px;font-weight:600;padding:1px 6px;border-radius:3px;margin-left:8px;">'
            f'{sign}${abs(dollar_change):,.0f} vs last wk</span>'
        )

        # Service-level monthly comparison
        svc_mtd = service_mtd_costs.get(service, 0.0)
        svc_prev_mtd = service_prev_mtd_costs.get(service, 0.0)
        svc_prev_full = service_prev_full_costs.get(service, 0.0)

        # Project this service for the full month
        svc_projected = (svc_mtd / days_elapsed) * date_info["days_in_month"] if days_elapsed > 0 else 0

        _, mtd_arrow = percent_change(svc_mtd, svc_prev_mtd)
        mtd_cmp_color = "#c62828" if "\u2191" in mtd_arrow else "#2e7d32" if "\u2193" in mtd_arrow else "#888"

        _, proj_arrow = percent_change(svc_projected, svc_prev_full)
        proj_cmp_color = "#c62828" if "\u2191" in proj_arrow else "#2e7d32" if "\u2193" in proj_arrow else "#888"

        prev_month_short = date_info["prev_month_name"].split()[0]  # "January"
        current_month_short = date_info["month_name"].split()[0]    # "February"

        monthly_comparison = (
            # MTD vs same point last month
            f'<div style="margin-top:4px;padding:6px 8px;background:#fafafa;border-radius:4px;font-size:10px;color:#666;">'
            f'<div style="display:flex;justify-content:space-between;margin-bottom:2px;">'
            f'<span>{current_month_short} day {days_elapsed}: <strong style="color:#222;">${svc_mtd:,.0f}</strong></span>'
            f'<span>vs {prev_month_short} day {days_elapsed}: <strong style="color:#222;">${svc_prev_mtd:,.0f}</strong>'
            f' <span style="color:{mtd_cmp_color};font-weight:600;">({mtd_arrow})</span></span></div>'
            # Projected vs full last month
            f'<div style="display:flex;justify-content:space-between;">'
            f'<span>{current_month_short} est: <strong style="color:#222;">~${svc_projected:,.0f}</strong></span>'
            f'<span>{prev_month_short} full: <strong style="color:#222;">${svc_prev_full:,.0f}</strong>'
            f' <span style="color:{proj_cmp_color};font-weight:600;">({proj_arrow})</span></span></div>'
            f'</div>'
        )

        new_badge = (
            '<span style="display:inline-block;background:#e3f2fd;color:#1565c0;'
            'font-size:9px;font-weight:700;padding:1px 5px;border-radius:3px;'
            'margin-left:6px;letter-spacing:0.5px;">NEW</span>'
            if prev_cost == 0 else ""
        )

        service_rows += (
            f'<div style="margin-bottom:14px;">'
            # Row 1: Service name + share % + NEW badge + change badge
            f'<div style="display:flex;align-items:center;margin-bottom:3px;">'
            f'<span style="font-size:13px;font-weight:600;color:#222;">{service}</span>'
            f'<span style="font-size:11px;color:#888;margin-left:6px;">({share:.0f}%)</span>'
            f'{new_badge}'
            f'{badge}'
            f'</div>'
            # Row 2: This week bar + amount
            f'<div style="display:flex;align-items:center;">'
            f'<div style="background:#2E75B6;height:14px;width:{bar_width}%;border-radius:3px;min-width:4px;"></div>'
            f'<span style="font-size:12px;color:#222;margin-left:6px;font-weight:700;">${cost:,.0f}</span>'
            f'</div>'
            # Row 3: Last week amount + monthly trend
            f'<p style="margin:3px 0 0 0;font-size:11px;color:#888;">'
            f'Last week: ${prev_cost:,.0f}'
            f' &nbsp;\u00b7&nbsp; <span style="color:{trend_color};">{trend_sym} {trend_label} this month</span></p>'
            # Row 4: Monthly comparison box
            f'{monthly_comparison}'
            f'</div>'
        )

    # Other services footnote (expandable)
    other_html = ""
    if len(sorted_services) > TOP_SERVICES_COUNT:
        other_total = sum(c for _, c in sorted_services[TOP_SERVICES_COUNT:])
        other_count = len(sorted_services) - TOP_SERVICES_COUNT

        other_rows = ""
        for svc, svc_cost in sorted_services[TOP_SERVICES_COUNT:]:
            svc_prev = prev_week_costs.get(svc, 0.0)
            if svc_cost < 0.50 and svc_prev < 0.50:
                continue
            svc_change = svc_cost - svc_prev
            svc_sign = "+" if svc_change > 0 else ""
            svc_change_color = "#c62828" if svc_change > 0 else "#2e7d32" if svc_change < 0 else "#888"
            if svc_prev == 0:
                svc_new = (
                    ' <span style="background:#e3f2fd;color:#1565c0;font-size:9px;'
                    'font-weight:700;padding:1px 4px;border-radius:3px;">NEW</span>'
                )
                prev_cell = f'<td style="padding:3px 8px;font-size:11px;text-align:right;color:#aaa;">—</td>'
                change_cell = f'<td style="padding:3px 8px;font-size:11px;text-align:right;color:#aaa;">—</td>'
            else:
                svc_new = ""
                prev_cell = f'<td style="padding:3px 8px;font-size:11px;color:#666;text-align:right;">${svc_prev:,.0f}</td>'
                change_cell = f'<td style="padding:3px 8px;font-size:11px;text-align:right;font-weight:600;color:{svc_change_color};">{svc_sign}${abs(svc_change):,.0f}</td>'
            other_rows += (
                f'<tr style="border-bottom:1px solid #f5f5f5;">'
                f'<td style="padding:3px 8px;font-size:11px;color:#444;text-align:left;">{svc}{svc_new}</td>'
                f'<td style="padding:3px 8px;font-size:11px;color:#222;text-align:right;font-weight:600;">${svc_cost:,.0f}</td>'
                f'{prev_cell}'
                f'{change_cell}'
                f'</tr>'
            )

        other_html = (
            f'<div style="margin-top:8px;text-align:center;">'
            f'<details style="display:inline-block;text-align:left;">'
            f'<summary style="font-size:11px;color:#999;cursor:pointer;'
            f'padding:4px 14px;border:1px solid #ddd;border-radius:12px;'
            f'user-select:none;list-style:none;text-align:center;">'
            f'+ {other_count} other services (${other_total:,.0f})</summary>'
            f'<table style="width:100%;border-collapse:collapse;margin-top:8px;">'
            f'<tr style="color:#aaa;font-size:10px;text-transform:uppercase;border-bottom:1px solid #eee;">'
            f'<td style="padding:2px 8px;text-align:left;">Service</td>'
            f'<td style="padding:2px 8px;text-align:right;">This wk</td>'
            f'<td style="padding:2px 8px;text-align:right;">Last wk</td>'
            f'<td style="padding:2px 8px;text-align:right;">Change</td></tr>'
            f'{other_rows}'
            f'</table>'
            f'</details>'
            f'</div>'
        )

    service_chart = (
        f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:14px 16px;margin:0 0 20px 0;">'
        f'<p style="margin:0 0 12px 0;font-size:14px;font-weight:700;color:#222;">Top Services This Week</p>'
        f'{service_rows}{other_html}</div>'
    )

    # --- MTD progress bar with month-over-month ---
    _, month_arrow = percent_change(mtd_total, prev_month_mtd_total)
    month_color = "#c62828" if "\u2191" in month_arrow else "#2e7d32" if "\u2193" in month_arrow else "#555"

    time_pct = min(int((days_elapsed / date_info["days_in_month"]) * 100), 100)
    spend_pct = min(int((mtd_total / estimated_month) * 100), 100) if estimated_month > 0 else 0

    pace_diff = spend_pct - time_pct
    if pace_diff > 15:
        bar_color, pace_label, pace_color = "#c62828", "\u2191 Ahead of pace", "#c62828"
    elif pace_diff > 5:
        bar_color, pace_label, pace_color = "#ef6c00", "\u2197 Slightly ahead", "#ef6c00"
    else:
        bar_color, pace_label, pace_color = "#2e7d32", "\u2192 On track", "#2e7d32"

    di = date_info  # shorthand for the template
    mtd_section = (
        f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:14px 16px;margin:0 0 20px 0;">'
        f'<p style="margin:0 0 12px 0;font-size:14px;font-weight:700;color:#222;">{di["month_name"]} Progress</p>'
        # Progress bar
        f'<div style="background:#eee;border-radius:4px;height:22px;position:relative;overflow:hidden;">'
        f'<div style="background:{bar_color};height:100%;width:{spend_pct}%;border-radius:4px;min-width:2px;"></div>'
        f'<div style="position:absolute;top:0;left:{time_pct}%;width:2px;height:100%;background:#222;opacity:0.3;"></div></div>'
        # Row 1: Spent vs Estimate
        f'<div style="display:flex;justify-content:space-between;margin-top:10px;padding-bottom:8px;border-bottom:1px solid #f0f0f0;">'
        f'<div><p style="margin:0;font-size:10px;color:#888;text-transform:uppercase;">Spent so far</p>'
        f'<p style="margin:2px 0 0 0;font-size:18px;font-weight:700;color:#222;">${mtd_total:,.0f}</p></div>'
        f'<div style="text-align:right;"><p style="margin:0;font-size:10px;color:#888;text-transform:uppercase;">'
        f'{"AWS Forecast" if aws_forecast else "Est. full month"}</p>'
        f'<p style="margin:2px 0 0 0;font-size:18px;font-weight:700;color:#222;">'
        f'{"${:,.0f}".format(aws_forecast) if aws_forecast else "~${:,.0f}".format(estimated_month)}</p>'
        f'{"<p style=\"margin:1px 0 0 0;font-size:10px;color:#888;\">simple est: ~${:,.0f}</p>".format(estimated_month) if aws_forecast else ""}'
        f'</div></div>'
        # Row 2: Day + Pace
        f'<div style="display:flex;justify-content:space-between;margin-top:8px;padding-bottom:8px;border-bottom:1px solid #f0f0f0;">'
        f'<span style="font-size:12px;color:#666;">Day {days_elapsed} of {di["days_in_month"]}</span>'
        f'<span style="font-size:12px;font-weight:600;color:{pace_color};">{pace_label}</span></div>'
        # Row 3: vs last month — prominent
        f'<div style="margin-top:8px;padding:10px 12px;background:#f7f7f7;border-radius:6px;">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;">'
        f'<span style="font-size:13px;font-weight:600;color:#222;">vs {di["prev_month_name"]} day {days_elapsed}</span>'
        f'<span style="font-size:16px;font-weight:700;color:{month_color};">${prev_month_mtd_total:,.0f} ({month_arrow})</span></div>'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;">'
        f'<span style="font-size:13px;font-weight:600;color:#222;">{di["prev_month_name"]} full month</span>'
        f'<span style="font-size:16px;font-weight:700;color:#222;">${prev_month_full_total:,.0f}</span></div></div>'
        f'</div>'
    )

    # --- Monthly history table with 3-month average ---
    history_html = ""
    if monthly_totals and len(monthly_totals) >= 2:
        # Find the max total for the bar chart scaling
        all_totals = [m["total"] for m in monthly_totals]
        max_total = max(all_totals) if all_totals else 1

        # Calculate 3-month average (completed months only)
        completed = [m for m in monthly_totals if m["is_complete"]]
        avg_months = completed[-3:] if len(completed) >= 3 else completed
        three_month_avg = sum(m["total"] for m in avg_months) / len(avg_months) if avg_months else 0

        # Determine overall trend from completed months
        if len(completed) >= 2:
            first_total = completed[0]["total"]
            last_total = completed[-1]["total"]
            trend_pct = ((last_total - first_total) / first_total) * 100 if first_total > 0 else 0
            if trend_pct > 10:
                trend_text = f"\u2191 Costs trending up ({trend_pct:.0f}% from {completed[0]['short_name']} to {completed[-1]['short_name']})"
                trend_color = "#d32f2f"
            elif trend_pct < -10:
                trend_text = f"\u2193 Costs trending down ({abs(trend_pct):.0f}% from {completed[0]['short_name']} to {completed[-1]['short_name']})"
                trend_color = "#388e3c"
            else:
                trend_text = f"\u2192 Costs relatively stable ({completed[0]['short_name']} to {completed[-1]['short_name']})"
                trend_color = "#666"
        else:
            trend_text = ""
            trend_color = "#666"

        # Build rows
        month_rows = ""
        for m in monthly_totals:
            bar_width = max(int((m["total"] / max_total) * 100), 3) if max_total > 0 else 3

            if m["is_current"]:
                display_total = aws_forecast if aws_forecast else m["total"]
                forecast_label = "AWS forecast" if aws_forecast else "projected"
                label = f'{m["short_name"]} <span style="font-size:10px;color:#999;">({forecast_label})</span>'
                bar_color = "#b0c4de"
                bar_style = "background:#b0c4de;"
                bar_width = max(int((display_total / max_total) * 100), 3) if max_total > 0 else 3
                amount = f'${display_total:,.0f} <span style="font-size:10px;color:#999;">(${m["actual"]:,.0f} actual)</span>'
                if aws_forecast:
                    amount += f' <span style="font-size:9px;color:#bbb;">simple est: ~${m["total"]:,.0f}</span>'
            else:
                label = m["short_name"]
                bar_style = "background:#2E75B6;"
                amount = f'${m["total"]:,.0f}'

                # Color highlight if above/below average
                if three_month_avg > 0:
                    diff_pct = ((m["total"] - three_month_avg) / three_month_avg) * 100
                    if diff_pct > 10:
                        amount += f' <span style="font-size:10px;color:#d32f2f;">(+{diff_pct:.0f}% vs avg)</span>'
                    elif diff_pct < -10:
                        amount += f' <span style="font-size:10px;color:#388e3c;">({diff_pct:.0f}% vs avg)</span>'

            month_rows += (
                f'<div style="margin-bottom:8px;">'
                f'<div style="display:flex;justify-content:space-between;margin-bottom:2px;">'
                f'<span style="font-size:12px;font-weight:600;color:#333;">{label}</span>'
                f'<span style="font-size:12px;color:#333;">{amount}</span></div>'
                f'<div style="{bar_style}height:12px;width:{bar_width}%;border-radius:3px;min-width:4px;"></div>'
                f'</div>'
            )

        # Average line
        avg_html = (
            f'<div style="margin-top:12px;padding:10px 12px;background:#f7f7f7;border-radius:6px;display:flex;justify-content:space-between;align-items:center;">'
            f'<span style="font-size:13px;font-weight:600;color:#222;">3-Month Average</span>'
            f'<span style="font-size:16px;font-weight:700;color:#222;">${three_month_avg:,.0f}<span style="font-size:11px;color:#888;font-weight:400;">/month</span></span></div>'
        )

        # Trend line
        trend_html = ""
        if trend_text:
            trend_html = (
                f'<p style="margin:8px 0 0 0;font-size:11px;color:{trend_color};font-weight:600;">{trend_text}</p>'
            )

        history_html = (
            f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:14px 16px;margin:0 0 20px 0;">'
            f'<p style="margin:0 0 10px 0;font-size:13px;font-weight:600;color:#333;">Monthly Cost History</p>'
            f'{month_rows}{avg_html}{trend_html}</div>'
        )

    # --- Insights section: burn rate, stability, top growers ---
    burn_color = "#c62828" if "\u2191" in daily_burn["arrow"] else "#2e7d32" if "\u2193" in daily_burn["arrow"] else "#555"

    # Top growers rows
    grower_rows = ""
    if top_growers:
        period_label = f'{top_growers[0]["old_month"]} \u2192 {top_growers[0]["new_month"]}'
        for g in top_growers:
            sign = "+" if g["dollar_growth"] > 0 else ""
            g_color = "#c62828" if g["dollar_growth"] > 0 else "#2e7d32"
            grower_rows += (
                f'<div style="display:flex;justify-content:space-between;align-items:center;padding:5px 0;border-bottom:1px solid #f5f5f5;">'
                f'<div>'
                f'<span style="font-size:12px;font-weight:600;color:#222;">{g["service"]}</span>'
                f'<span style="font-size:10px;color:#888;margin-left:6px;">'
                f'${g["old_cost"]:,.0f} \u2192 ${g["new_cost"]:,.0f}</span>'
                f'</div>'
                f'<span style="font-size:12px;font-weight:600;color:{g_color};">'
                f'{sign}${abs(g["dollar_growth"]):,.0f}</span></div>'
            )
    else:
        period_label = ""
        grower_rows = '<p style="font-size:12px;color:#888;margin:4px 0;">Need more data</p>'

    insights_html = (
        f'<div style="background:#fff;border:1px solid #e0e0e0;border-radius:8px;padding:14px 16px;margin:0 0 20px 0;">'
        f'<p style="margin:0 0 12px 0;font-size:14px;font-weight:700;color:#222;">Key Metrics</p>'
        # Burn rate + Stability side by side
        f'<div style="display:flex;gap:10px;margin-bottom:14px;">'
        f'<div style="flex:1;background:#f7f7f7;border-radius:6px;padding:10px 12px;text-align:center;">'
        f'<p style="margin:0;font-size:10px;color:#888;text-transform:uppercase;">Daily Burn Rate</p>'
        f'<p style="margin:3px 0 0 0;font-size:18px;font-weight:700;color:#222;">${daily_burn["current"]:,.0f}<span style="font-size:11px;font-weight:400;color:#888;">/day</span></p>'
        f'<p style="margin:2px 0 0 0;font-size:10px;color:{burn_color};">{daily_burn["arrow"]} vs last month (${daily_burn["previous"]:,.0f}/day)</p></div>'
        f'<div style="flex:1;background:#f7f7f7;border-radius:6px;padding:10px 12px;text-align:center;">'
        f'<p style="margin:0;font-size:10px;color:#888;text-transform:uppercase;">Weekly Stability</p>'
        f'<p style="margin:3px 0 0 0;font-size:18px;font-weight:700;color:{stability["color"]};">{stability["level"]}</p>'
        f'<p style="margin:2px 0 0 0;font-size:10px;color:#888;">{stability["detail"]}</p></div></div>'
        # Top 3 growers
        f'<div style="border-top:1px solid #f0f0f0;padding-top:10px;">'
        f'<p style="margin:0 0 6px 0;font-size:12px;font-weight:600;color:#222;">Biggest Movers ({period_label})</p>'
        f'{grower_rows}</div>'
        f'</div>'
    )

    # --- YTD summary table ---
    ytd_html = build_ytd_section(
        date_info["monthly_history"], daily_data, services
    )

    # Build estimate display text
    if aws_forecast is not None:
        estimate_line = (
            f'<p style="margin:2px 0 0 0;font-size:12px;color:#666;">'
            f'AWS forecast: <strong>${aws_forecast:,.0f}</strong>'
            f' &nbsp;\u00b7&nbsp; simple est: ~${estimated_month:,.0f}</p>'
        )
    else:
        estimate_line = (
            f'<p style="margin:2px 0 0 0;font-size:12px;color:#666;">'
            f'est. full month: ~${estimated_month:,.0f}</p>'
        )

    # --- ASSEMBLE ---
    return (
        f'<!DOCTYPE html>\n<html><head><meta charset="utf-8"></head>\n'
        f'<body style="font-family:-apple-system,BlinkMacSystemFont,\'Segoe UI\',Roboto,sans-serif;'
        f'color:#222;max-width:580px;margin:0 auto;padding:20px;line-height:1.4;">\n'
        # Header
        f'<div style="margin-bottom:20px;">'
        f'<h2 style="margin:0 0 2px 0;font-size:17px;color:#111;">AWS Weekly Cost Report</h2>'
        f'<p style="margin:0;font-size:13px;color:#777;">{di["last_week_label"]}</p></div>\n'
        # Executive summary
        f'<div style="background:#f0f4f8;border-radius:6px;padding:10px 14px;margin-bottom:20px;">'
        f'<p style="margin:0;font-size:13px;color:#1a3a5c;line-height:1.5;">{summary}</p></div>\n'
        # Hero: weekly total
        f'<div style="text-align:center;margin-bottom:20px;padding:16px 0;">'
        f'<p style="margin:0 0 2px 0;font-size:11px;color:#888;text-transform:uppercase;letter-spacing:1px;">Last Week Total</p>'
        f'<p style="margin:0;font-size:36px;font-weight:800;color:#111;">${last_week_total:,.0f}</p>'
        f'<p style="margin:4px 0 0 0;font-size:15px;font-weight:600;color:{header_color};">{week_change} vs previous week</p>'
        f'{straddle_html}</div>\n'
        # MTD card
        f'<div style="background:#f7f7f7;border-radius:6px;padding:12px 16px;margin-bottom:20px;text-align:center;">'
        f'<p style="margin:0 0 2px 0;font-size:11px;color:#888;text-transform:uppercase;letter-spacing:0.5px;">Month-to-Date</p>'
        f'<p style="margin:0;font-size:22px;font-weight:bold;color:#111;">${mtd_total:,.0f}</p>'
        f'{estimate_line}</div>\n'
        # Main sections
        f'{anomaly_html}\n{service_chart}\n{mtd_section}\n{history_html}\n'
        f'{insights_html}\n{ytd_html}\n'
        # Feedback links (GitHub issues + email; either can be blank to hide)

        f'<div style="text-align:center;margin:20px 0 16px 0;padding-top:16px;border-top:1px solid #eee;">'
        f'<p style="margin:0;font-size:12px;color:#666;">{FEEDBACK_TEXT} '
        f'''{('<a href="' + FEEDBACK_LINK + '" style="color:#2E75B6;text-decoration:none;font-weight:600;">Open an issue on GitHub</a>') if FEEDBACK_LINK else ''}'''
        f'''{(' &nbsp;·&nbsp; ') if (FEEDBACK_LINK and FEEDBACK_EMAIL) else ''}'''
        f'''{('<a href="mailto:' + FEEDBACK_EMAIL + '" style="color:#2E75B6;text-decoration:none;font-weight:600;">Email me</a>') if FEEDBACK_EMAIL else ''}'''
        f'</p></div>\n'
        f'<p style="margin:8px 0 0 0;font-size:10px;color:#aaa;text-align:center;">'
        f'Generated {datetime.now().strftime("%Y-%m-%d %H:%M")} \u00b7 Data may be delayed up to 24h \u00b7 Costs in USD (unblended)</p>\n'
        f'</body></html>'
    )


# =========================================================================
# MAIN
# =========================================================================

def generate(aws_forecast: float | None = None):
    """
    Main entry point. Reads CSV, analyzes, generates HTML, saves report.
    Args:
        aws_forecast: Optional AWS Cost Explorer forecast amount.
    Returns (html_content, subject_line, report_filepath) for use by send_email.py.
    """
    print("=" * 55)
    print("  AWS Weekly Cost Report")
    print("=" * 55 + "\n")

    # Read data
    csv_file = find_latest_csv()
    print(f"  CSV: {csv_file.name}")
    data = read_cost_csv(csv_file)
    all_dates = sorted(data["daily"].keys())
    print(f"  {len(data['services'])} services, {len(all_dates)} days ({all_dates[0]} to {all_dates[-1]})\n")

    # Calculate ranges
    date_info = calculate_date_ranges(all_dates)
    weeks = date_info["weeks"]
    services = data["services"]

    # Validate
    if not weeks[0]["dates"]:
        print("  WARNING: No data for last completed week!")
        print(f"  Expected: {date_info['last_week_label']}")
        print(f"  CSV range: {all_dates[0]} to {all_dates[-1]}")
        sys.exit(1)

    # Calculate costs
    last_week = sum_costs(data["daily"], weeks[0]["dates"], services)
    prev_week = sum_costs(data["daily"], weeks[1]["dates"], services)
    mtd_total = sum(sum_costs(data["daily"], date_info["mtd_dates"], services).values())
    prev_month_mtd = sum(sum_costs(data["daily"], date_info["prev_month_mtd_dates"], services).values())
    prev_month_full = sum(sum_costs(data["daily"], date_info["prev_month_all_dates"], services).values())

    last_week_total = sum(last_week.values())
    prev_week_total = sum(prev_week.values())
    _, week_change = percent_change(last_week_total, prev_week_total)

    # Analysis
    anoms = detect_anomalies(last_week, prev_week)
    changes = get_top_changes(last_week, prev_week)

    # Monthly history
    monthly_totals = []
    for mh in date_info["monthly_history"]:
        actual = sum(sum_costs(data["daily"], mh["dates"], services).values())
        if mh["is_current"]:
            # Use MTD total (anchored to Sunday) for consistent projection
            mtd_days = date_info["days_elapsed"]
            mtd_dim = date_info["days_in_month"]
            daily_avg = mtd_total / mtd_days if mtd_days > 0 else 0
            projected = daily_avg * mtd_dim
            monthly_totals.append({
                "short_name": mh["short_name"],
                "total": projected,
                "actual": mtd_total,
                "is_complete": False,
                "is_current": True,
            })
        else:
            monthly_totals.append({
                "short_name": mh["short_name"],
                "total": actual,
                "actual": actual,
                "is_complete": mh["is_complete"],
                "is_current": False,
            })

    # Print summary
    print(f"  Last week:    ${last_week_total:,.2f} ({week_change})")
    print(f"  MTD:          ${mtd_total:,.2f}")
    print(f"  vs last mo:   ${prev_month_mtd:,.2f}")

    if monthly_totals:
        print(f"\n  Monthly history:")
        for m in monthly_totals:
            tag = " (projected)" if m["is_current"] else ""
            print(f"    {m['short_name']}: ${m['total']:,.0f}{tag}")
        completed = [m for m in monthly_totals if m["is_complete"]]
        if len(completed) >= 2:
            avg_months = completed[-3:] if len(completed) >= 3 else completed
            avg = sum(m["total"] for m in avg_months) / len(avg_months)
            print(f"    3-month avg: ${avg:,.0f}")

    if anoms:
        print(f"\n  \u26a0 {len(anoms)} anomalies:")
        for a in anoms:
            print(f"    {a['service']}: +${a['increase']:,.0f}")
    else:
        print(f"\n  \u2713 No anomalies")

    print(f"\n  Top changes:")
    for tc in changes:
        sign = "+" if tc["dollar_change"] > 0 else ""
        print(f"    {tc['service']}: {sign}${tc['dollar_change']:,.0f}")

    # New metrics
    burn = calculate_daily_burn(
        data["daily"], date_info["mtd_dates"],
        date_info["prev_month_all_dates"], services,
    )
    print(f"\n  Daily burn: ${burn['current']:,.0f}/day ({burn['arrow']})")

    week_vals = [sum(sum_costs(data["daily"], w["dates"], services).values()) for w in weeks if w["dates"]]
    stability = calculate_weekly_stability(week_vals)
    print(f"  Stability: {stability['symbol']} {stability['level']} — {stability['detail']}")

    top_growers = find_top_growing_services(
        date_info["monthly_history"], data["daily"], services,
    )
    if top_growers:
        print(f"  Top growers ({top_growers[0]['old_month']} \u2192 {top_growers[0]['new_month']}):")
        for g in top_growers:
            sign = "+" if g["dollar_growth"] > 0 else ""
            print(f"    {g['service']}: {sign}${g['dollar_growth']:,.0f}")

    # Service-level monthly comparisons
    svc_mtd = sum_costs(data["daily"], date_info["mtd_dates"], services)
    svc_prev_mtd = sum_costs(data["daily"], date_info["prev_month_mtd_dates"], services)
    svc_prev_full = sum_costs(data["daily"], date_info["prev_month_all_dates"], services)

    # Generate HTML
    html = build_html_report(
        date_info=date_info,
        last_week_costs=last_week,
        prev_week_costs=prev_week,
        mtd_total=mtd_total,
        prev_month_mtd_total=prev_month_mtd,
        prev_month_full_total=prev_month_full,
        anomalies=anoms,
        top_changes=changes,
        daily_data=data["daily"],
        mtd_dates=date_info["mtd_dates"],
        monthly_totals=monthly_totals,
        daily_burn=burn,
        stability=stability,
        top_growers=top_growers,
        service_mtd_costs=svc_mtd,
        service_prev_mtd_costs=svc_prev_mtd,
        service_prev_full_costs=svc_prev_full,
        services=services,
        aws_forecast=aws_forecast,
    )

    # Save report
    REPORTS_DIR.mkdir(exist_ok=True)
    filename = f"report_{date_info['last_week_file_label']}.html"
    report_path = REPORTS_DIR / filename
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)

    subject = f"AWS Weekly Cost Report \u2014 {date_info['last_week_label']}"

    print(f"\n  \u2713 Report saved: reports/{filename}")

    # Open in browser
    try:
        webbrowser.open(str(report_path))
    except:
        pass

    return html, subject, report_path


if __name__ == "__main__":
    generate()

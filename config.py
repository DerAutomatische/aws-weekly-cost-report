"""
config.py — All settings for the AWS Cost Report tool.
Edit this file to customize the report behavior.
"""

from pathlib import Path

# === PATHS ===
# All paths are relative to this file's location
PROJECT_DIR = Path(__file__).parent
CSV_DIR = PROJECT_DIR / "csv_exports"
REPORTS_DIR = PROJECT_DIR / "reports"

# === REPORT SETTINGS ===
TOP_SERVICES_COUNT = 5                  # How many services to show in the chart
ANOMALY_THRESHOLD_PERCENT = 50          # Flag if cost increase exceeds this %
ANOMALY_MIN_COST_USD = 100.00           # Ignore services costing less than this per week
ANOMALY_MIN_INCREASE_USD = 50.00        # Ignore if the dollar increase is less than this
TOP_CHANGES_COUNT = 3                   # How many "biggest movers" to track
MONTHLY_TREND_THRESHOLD_PERCENT = 15    # % change between month halves to flag as rising/falling

# Services to exclude from analysis (e.g., Tax is not actionable)
EXCLUDED_SERVICES = [
    "Tax",
]

# === FEEDBACK ===
# Where readers can send feedback. The report footer links to both of these.
# FEEDBACK_LINK is any URL (GitHub issues, a Teams/Slack chat, etc.).
# FEEDBACK_EMAIL is shown as a "mailto:" link. Set either to "" to hide it.
FEEDBACK_LINK = "https://github.com/DerAutomatische/aws-weekly-cost-report/issues"
FEEDBACK_EMAIL = "ihab.khoubini@gmx.de"
FEEDBACK_TEXT = "Found a bug or have an idea?"

# === EMAIL SETTINGS ===
# Replace these placeholders with the real recipients before running.
EMAIL_TO = [
    "recipient1@example.com",
    "recipient2@example.com",
    # "team@example.com",
]
EMAIL_CC = [
    # "finance@example.com",
]
EMAIL_SUBJECT_PREFIX = "AWS Weekly Cost Report"

"""
send_email.py — Generate the report, preview it, and send via Outlook.

Usage:
    python send_email.py

Flow:
1. Asks for AWS forecast (optional)
2. Generates the HTML report
3. Opens preview in browser
4. Asks how to send: Outlook review / Outlook send / manual copy-paste

Requirements:
    pip install pywin32   (one-time setup, for Outlook integration)
"""

import sys
import webbrowser
from generate_report import generate
from config import EMAIL_TO, EMAIL_CC


def ask_aws_forecast() -> float | None:
    """
    Prompt for the AWS Cost Explorer forecast amount.
    Accepts German format (8066,75) or English format (8066.75).
    Press Enter to skip.
    """
    print()
    print("  " + "-" * 50)
    print("  Open AWS Cost Explorer → check the forecasted")
    print("  amount for this month, then type it below.")
    print("  " + "-" * 50)
    print()
    try:
        raw = input("  AWS forecast (or Enter to skip): ").strip()
        if not raw:
            return None

        # Clean up: remove $, spaces, dots used as thousands separator
        cleaned = raw.replace("$", "").replace(" ", "")

        # Handle German format: 8066,75 or 8.066,75
        # If there's a comma and it looks like a decimal separator
        if "," in cleaned:
            # If format is like 8.066,75 (dots as thousands, comma as decimal)
            if "." in cleaned and cleaned.index(".") < cleaned.index(","):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                # Simple case: 8066,75
                cleaned = cleaned.replace(",", ".")

        value = float(cleaned)
        print(f"  ✓ AWS forecast: ${value:,.2f}")
        return value

    except (ValueError, EOFError):
        print("  ⚠ Could not parse — skipping forecast.")
        return None


def send_via_outlook(subject: str, html_body: str, to: list, cc: list = None, preview: bool = True) -> bool:
    """
    Create an Outlook email with the HTML report as the body.
    """
    try:
        import win32com.client
    except ImportError:
        print()
        print("  pywin32 is not installed. Run this once:")
        print("  pip install pywin32")
        print()
        print("  After installing, restart VS Code and try again.")
        print("  In the meantime, use option [3] to copy-paste manually.")
        return False

    try:
        outlook = win32com.client.Dispatch("Outlook.Application")
        mail = outlook.CreateItem(0)  # 0 = olMailItem

        mail.To = "; ".join(to)
        if cc:
            mail.CC = "; ".join(cc)
        mail.Subject = subject
        mail.HTMLBody = html_body

        if preview:
            mail.Display()
        else:
            mail.Send()

        return True

    except Exception as e:
        print(f"\n  Outlook error: {e}")
        print("  Make sure Outlook desktop is open and running.")
        return False


def main():
    # Step 1: Ask for AWS forecast
    aws_forecast = ask_aws_forecast()

    # Step 2: Generate the report
    html, subject, report_path = generate(aws_forecast=aws_forecast)

    # Step 3: Open preview in browser
    print()
    try:
        webbrowser.open(str(report_path))
        print("  Preview opened in your browser.")
    except:
        print(f"  Open preview manually: {report_path}")

    # Step 4: Ask what to do
    print()
    print("  " + "=" * 50)
    print("  READY TO SEND")
    print("  " + "=" * 50)
    print()
    print(f"  Subject: {subject}")
    print(f"  To:      {', '.join(EMAIL_TO)}")
    if EMAIL_CC:
        print(f"  CC:      {', '.join(EMAIL_CC)}")
    print()
    print("  [1] Open in Outlook for review (recommended)")
    print("  [2] Send immediately via Outlook")
    print("  [3] Just save — I'll copy-paste manually")
    print()

    choice = input("  Choice (1/2/3): ").strip()

    if choice == "1":
        print("\n  Opening in Outlook...")
        cc = EMAIL_CC if EMAIL_CC else None
        if send_via_outlook(subject, html, EMAIL_TO, cc, preview=True):
            print("  ✓ Email opened in Outlook — review it and hit Send!")
        else:
            print(f"\n  Fallback: open {report_path.name} in browser")
            print("  Ctrl+A → Ctrl+C → paste into Outlook → Send")

    elif choice == "2":
        print()
        print(f"  Sending to: {', '.join(EMAIL_TO)}")
        if EMAIL_CC:
            print(f"  CC: {', '.join(EMAIL_CC)}")
        confirm = input("  Confirm send? (y/n): ").strip().lower()
        if confirm == "y":
            cc = EMAIL_CC if EMAIL_CC else None
            if send_via_outlook(subject, html, EMAIL_TO, cc, preview=False):
                print("  ✓ Email sent!")
            else:
                print("  Send failed. Use option [3] instead.")
        else:
            print("  Cancelled.")

    else:
        print(f"\n  ✓ Report saved: {report_path}")
        print("  Open it in browser → Ctrl+A → Ctrl+C → paste into Outlook")

    print()


if __name__ == "__main__":
    main()

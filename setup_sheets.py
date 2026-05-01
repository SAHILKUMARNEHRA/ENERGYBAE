#!/usr/bin/env python3
"""
Setup script for Google Sheets integration.
Creates service account credentials and shares the sheet.

INSTRUCTIONS:
1. Go to https://console.cloud.google.com/
2. Create a new project (or select existing)
3. Enable "Google Sheets API" and "Google Drive API"
4. Go to APIs & Services > Credentials
5. Click "Create Credentials" > "Service Account"
6. Name it "energybae-solar" and click Create
7. Skip the optional permissions, click Done
8. Click on the created service account
9. Go to "Keys" tab > "Add Key" > "Create New Key" > JSON
10. Download the JSON file
11. Save it as: solar-bill-automation/credentials/service_account.json
12. Open the Google Sheet and share it with the service account email
   (the email is in the JSON file under "client_email")
   Give it "Editor" access.

After setup, run: python3 setup_sheets.py --test
"""

import os
import sys
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
CREDS_DIR = PROJECT_ROOT / "credentials"
CREDS_FILE = CREDS_DIR / "service_account.json"
SHEET_ID = "1bJO0jp1uaFPs0Gu0NfZNV9-kHXm8Wd0bylW7c8srrwU"


def check_credentials():
    """Check if service account credentials exist."""
    if CREDS_FILE.exists():
        with open(CREDS_FILE) as f:
            creds = json.load(f)
        email = creds.get("client_email", "unknown")
        print(f"✅ Service account found: {email}")
        print(f"   Make sure to share the Google Sheet with this email!")
        return True
    else:
        print("❌ No service account credentials found.")
        print(f"   Expected location: {CREDS_FILE}")
        print("\n   Follow the instructions at the top of this file to set up.")
        return False


def test_connection():
    """Test the Google Sheets connection."""
    if not check_credentials():
        return False

    try:
        import gspread
        gc = gspread.service_account(filename=str(CREDS_FILE))
        sh = gc.open_by_key(SHEET_ID)
        ws = sh.sheet1
        title = sh.title
        print(f"✅ Successfully connected to sheet: '{title}'")
        print(f"   Sheet URL: https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit")

        # Read a test cell
        val = ws.acell("B1").value
        print(f"   Cell B1 = '{val}'")

        # Test write
        print("   Testing write access...")
        # Write to an empty cell and restore
        test_cell = "K1"
        original = ws.acell(test_cell).value
        ws.update(test_cell, [["TEST"]], value_input_option="USER_ENTERED")
        ws.update(test_cell, [[original or ""]], value_input_option="USER_ENTERED")
        print("✅ Write access confirmed!")

        return True

    except Exception as e:
        print(f"❌ Connection failed: {e}")
        return False


if __name__ == "__main__":
    # Create credentials directory
    CREDS_DIR.mkdir(exist_ok=True)

    if "--test" in sys.argv:
        test_connection()
    else:
        check_credentials()
        print("\nTo test the connection, run: python3 setup_sheets.py --test")

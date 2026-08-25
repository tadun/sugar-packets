"""
One-time setup: creates the Sugar Packet Collection Google Sheet with headers and formatting.

Usage (from sugar_packets/):
    python scripts/setup_sheets.py

After running, copy the printed sheet_id into config/config.yaml.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from utils import load_config, get_credentials

import gspread

HEADERS = [
    "ID", "Brand", "Country", "Sugar Type", "Shape",
    "Year Acquired", "Front Photo URL", "Back Photo URL",
    "Notes", "Status", "Date Added",
]


def main() -> None:
    config = load_config()
    g = config["google"]
    creds = get_credentials(g["credentials_file"])

    gc = gspread.authorize(creds)

    try:
        sh = gc.open(g["sheet_name"])
        print(f"Sheet '{g['sheet_name']}' already exists — skipping creation.")
    except gspread.SpreadsheetNotFound:
        sh = gc.create(g["sheet_name"])
        print(f"Created new sheet: '{g['sheet_name']}'")

    ws = sh.sheet1
    ws.update_title("Collection")

    if ws.row_values(1) != HEADERS:
        ws.update([HEADERS], "A1")
        sh.batch_update({
            "requests": [{
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": ws.id,
                        "gridProperties": {"frozenRowCount": 1},
                    },
                    "fields": "gridProperties.frozenRowCount",
                }
            }]
        })
        print("Headers written and top row frozen.")

    print(f"\nSheet URL : https://docs.google.com/spreadsheets/d/{sh.id}")
    print(f"Sheet ID  : {sh.id}")
    print("\nCopy the Sheet ID into config/config.yaml → google.sheet_id")


if __name__ == "__main__":
    main()

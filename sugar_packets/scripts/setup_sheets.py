"""
One-time setup: creates the Sugar Packet Collection Google Sheet with headers and formatting.

Usage (from sugar_packets/):
    python scripts/setup_sheets.py

After running, copy the printed sheet_id into config/config.yaml.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gspread
from googleapiclient.discovery import build  # type: ignore[import-untyped]
from utils import get_credentials, load_config

HEADERS = [
    "ID", "Brand", "Country", "Sugar Type", "Shape",
    "Year Acquired", "Front Photo URL", "Back Photo URL",
    "Notes", "Status", "Date Added",
]


def _require(value: str, key: str) -> str:
    if not value or value.strip() in ("", "."):
        print(f"ERROR: '{key}' is not set in config/config.yaml.")
        print("       See config/config.yaml.template for instructions.")
        sys.exit(1)
    return value


def main() -> None:
    config = load_config()
    g = config["google"]
    _require(g.get("credentials_file", ""), "google.credentials_file")
    _require(g.get("drive_folder_id", ""), "google.drive_folder_id")
    creds = get_credentials(g["credentials_file"])

    gc = gspread.authorize(creds)

    try:
        sh = gc.open(g["sheet_name"])
        print(f"Sheet '{g['sheet_name']}' already exists — skipping creation.")
    except gspread.SpreadsheetNotFound:
        # Create the sheet inside the user's Drive folder so it uses the user's
        # storage quota rather than the service account's (which has none).
        drive = build("drive", "v3", credentials=creds)
        file_meta = {
            "name": g["sheet_name"],
            "mimeType": "application/vnd.google-apps.spreadsheet",
            "parents": [g["drive_folder_id"]],
        }
        created = drive.files().create(body=file_meta, fields="id").execute()
        sh = gc.open_by_key(created["id"])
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

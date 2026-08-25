"""
Re-sort the Google Sheet: Shape → Sugar Type → Country → Brand (A–Z).

Usage (from sugar_packets/):
    python scripts/sort_collection.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from utils import load_config, get_credentials

import gspread

SORT_KEYS = ["Shape", "Sugar Type", "Country", "Brand"]


def main() -> None:
    config = load_config()
    g = config["google"]
    creds = get_credentials(g["credentials_file"])

    gc = gspread.authorize(creds)
    ws = gc.open_by_key(g["sheet_id"]).sheet1

    all_values = ws.get_all_values()
    if len(all_values) < 2:
        print("Nothing to sort — sheet has no data rows.")
        return

    header = all_values[0]
    data = all_values[1:]
    print(f"Sorting {len(data)} rows by: {' → '.join(SORT_KEYS)}")

    col = {name: header.index(name) for name in SORT_KEYS}
    data.sort(key=lambda row: tuple(row[col[k]].lower() for k in SORT_KEYS))

    end_col = chr(ord("A") + len(header) - 1)
    end_row = len(data) + 1
    ws.update(data, f"A2:{end_col}{end_row}")
    print(f"Done — {len(data)} rows re-sorted.")


if __name__ == "__main__":
    main()

"""
Ingest a session folder into Google Sheets and Google Drive.

Usage (from sugar_packets/):
    python scripts/ingest.py photos/processed/session_001

The session folder must contain:
  - metadata.csv      (see docs/metadata_template.csv for the format)
  - {prefix}_F.jpg    front photo for each row in metadata.csv
  - {prefix}_B.jpg    back photo for each row in metadata.csv

Missing photos are warned and skipped; the rest of the session still ingests.
"""
import csv
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import gspread
from googleapiclient.discovery import build  # type: ignore[import-untyped]
from googleapiclient.http import \
    MediaFileUpload  # type: ignore[import-untyped]
from gspread.utils import ValueInputOption
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).parent))
from utils import get_credentials, load_config


def _upload_photo(drive, file_path: Path, folder_id: str) -> str:
    """Upload a JPEG to Drive and return a public view URL."""
    meta = {"name": file_path.name, "parents": [folder_id]}
    media = MediaFileUpload(str(file_path), mimetype="image/jpeg")
    f = drive.files().create(body=meta, media_body=media, fields="id").execute()
    drive.permissions().create(
        fileId=f["id"],
        body={"role": "reader", "type": "anyone"},
    ).execute()
    return f"https://drive.google.com/file/d/{f['id']}/view"


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python scripts/ingest.py <session_folder>")
        sys.exit(1)

    session_dir = Path(sys.argv[1])
    metadata_path = session_dir / "metadata.csv"

    if not session_dir.is_dir():
        print(f"ERROR: '{session_dir}' is not a directory.")
        sys.exit(1)
    if not metadata_path.exists():
        print(f"ERROR: metadata.csv not found in '{session_dir}'.")
        sys.exit(1)

    config = load_config()
    g = config["google"]
    creds = get_credentials(g["credentials_file"])

    gc = gspread.authorize(creds)
    ws = gc.open_by_key(g["sheet_id"]).sheet1

    drive = build("drive", "v3", credentials=creds)
    folder_id = g["drive_folder_id"]

    with open(metadata_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    today = datetime.now(tz=timezone.utc).date().isoformat()
    new_rows = []
    skipped = 0

    for row in tqdm(rows, desc="Ingesting packets"):
        prefix = row["filename_prefix"]
        front_path = session_dir / f"{prefix}_F.jpg"
        back_path  = session_dir / f"{prefix}_B.jpg"

        if not front_path.exists() and not back_path.exists():
            print(f"  WARNING: no photos found for '{prefix}' — skipping row.")
            skipped += 1
            continue

        front_url = _upload_photo(drive, front_path, folder_id) if front_path.exists() else ""
        back_url  = _upload_photo(drive, back_path,  folder_id) if back_path.exists()  else ""

        packet_id = uuid.uuid4().hex[:8].upper()
        new_rows.append([
            packet_id,
            row.get("brand", ""),
            row.get("country", ""),
            row.get("sugar_type", ""),
            row.get("shape", ""),
            row.get("year", ""),
            front_url,
            back_url,
            row.get("notes", ""),
            "active",
            today,
        ])

    if new_rows:
        ws.append_rows(new_rows, value_input_option=ValueInputOption.user_entered)

    print(f"\nDone — {len(new_rows)} packets added, {skipped} skipped.")


if __name__ == "__main__":
    main()

# Sugar Packet Collection

A pipeline for cataloguing, deduplicating, and visually searching a physical sugar packet collection (~3,000 packets).

## Collection Stats

| | |
| --- | --- |
| Total packets | ~3,000 |
| Database | Google Sheets |
| Photo storage | Google Drive |
| Started | 2026 |

## Roadmap

| Cycle | Status | Scope |
| ------- | -------- | ------- |
| **1 — Foundation** | Done | Google Sheets schema · bulk ingestion pipeline · DSLR shooting guide |
| **2 — Deduplication & Sorting** | Done | CLIP-based duplicate detection · sort by shape / type / country / A–Z |
| **3 — Mobile Recognition** | Done | FastAPI server · Gemini 2.0 Flash · iOS Shortcut |

## Tech Stack

| Tool | Purpose |
| ------ | --------- |
| Python 3.11+ | All scripting |
| gspread | Google Sheets read / write |
| Google Drive API | Photo storage |
| open-clip-torch | Local image embeddings for deduplication (Cycle 2) |
| Gemini 2.0 Flash | Free-tier mobile packet recognition (Cycle 3) |
| FastAPI | Mobile lookup server (Cycle 3) |

---

## Setup

### 1. Prerequisites

- Python 3.11+
- A Google account
- A Google Cloud project with **Google Sheets API** and **Google Drive API** enabled

### 2. Python environment

```bash
cd sugar_packets
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Google API credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com) → IAM & Admin → Service Accounts
2. Create a new service account and download its JSON key
3. Save the key as `config/credentials.json` — **this file is gitignored, never commit it**
4. Enable **Google Sheets API** and **Google Drive API** for the project
5. In Google Drive, create a folder for packet photos and share it with the service account email (Editor access)

### 4. Configuration

```bash
cp config/config.yaml.template config/config.yaml
```

Fill in `config/config.yaml`:

| Key | What to put |
| ----- | ------------- |
| `credentials_file` | `config/credentials.json` |
| `sheet_name` | Name for the new sheet, e.g. `Sugar Packet Collection` |
| `drive_folder_id` | ID from the Drive folder URL: `.../folders/<ID>` |

### 5. Initialise the Google Sheet

```bash
python scripts/setup_sheets.py
```

The script creates the sheet, writes the header row, freezes it, and prints the `sheet_id`. Copy that ID into `config/config.yaml → google.sheet_id`.

---

## Database Schema

| Column | Type | Notes |
| -------- | ------ | ------- |
| ID | string | 8-char UUID, auto-generated |
| Brand | string | e.g. `Domino`, `Tate & Lyle` |
| Country | string | e.g. `USA`, `United Kingdom` |
| Sugar Type | enum | `white` · `brown` · `raw` · `sweetener` · `other` |
| Shape | enum | `rectangle` · `square` · `tube` · `pillow` · `sachet` · `other` |
| Year Acquired | integer | 4-digit year |
| Front Photo URL | URL | Google Drive public view link |
| Back Photo URL | URL | Google Drive public view link |
| Notes | string | Free text |
| Status | enum | `active` · `duplicate` |
| Date Added | date | ISO-8601 |

---

## Ingesting Packets

### 1. Prepare a session folder

Organise each DSLR shoot as a numbered session under `photos/processed/`:

```text
photos/processed/session_001/
  metadata.csv          ← one row per packet
  session_001_01_F.jpg  ← front photo
  session_001_01_B.jpg  ← back photo
  session_001_02_F.jpg
  session_001_02_B.jpg
  ...
```

**`metadata.csv` columns:** `filename_prefix, brand, country, sugar_type, shape, year, notes`

See [docs/metadata_template.csv](docs/metadata_template.csv) for a worked example.

### 2. Run ingest

```bash
python scripts/ingest.py photos/processed/session_001
```

Each packet's photos are uploaded to Google Drive and a new row is appended to the sheet. Progress is shown per packet. Missing photos are warned and skipped.

---

## DSLR Shooting Guide

### Equipment

- DSLR or mirrorless on a **copy stand** or tripod at a fixed height
- Neutral **grey or white foam board** background (A2 / A1 size)
- Diffused overhead lighting — avoid shadows and reflections on glossy packets
- A **colour + scale reference card** in the top-left corner of the first frame per session

### Batch workflow

1. Lay **20–24 packets** face-up in a labelled grid on the board
2. Place a numbered session card in frame (e.g. `Session 001`)
3. Shoot **all fronts** in one overhead frame
4. Flip all packets in place — maintain grid positions exactly
5. Shoot **all backs**
6. Transfer files to `photos/raw/session_XXX/`
7. Crop individual packets into `photos/processed/session_XXX/`
8. Fill in `metadata.csv` for that session
9. Run `python scripts/ingest.py photos/processed/session_XXX`

**Estimated time at 20 packets per session:**

| | |
| --- | --- |
| Sessions needed | ~150 |
| Time per session | ~10–15 min (shoot + transfer + metadata) |
| Total | ~25–35 hours across multiple sittings |

### Group shot vs. individual crops

- **Fast start:** ingest the full group shot as the `Front Photo URL` and note the grid position in `Notes` (e.g. `row 2 col 3`). Automated individual cropping will be added in Cycle 2.
- **Best quality:** crop each packet individually before ingesting — provides clean per-packet thumbnails.

### File naming convention

```text
{session}_{position}_F.jpg    ← front
{session}_{position}_B.jpg    ← back

Examples:
  session_001_01_F.jpg
  session_001_01_B.jpg
  session_012_24_F.jpg
```

---

## Project Structure

```text
sugar_packets/
├── config/
│   ├── config.yaml.template   ← copy to config.yaml and fill in credentials
│   └── credentials.json       ← gitignored — add your own service account key
├── docs/
│   └── metadata_template.csv
├── photos/
│   ├── raw/                   ← gitignored — original DSLR group shots
│   └── processed/             ← gitignored — individual crops + metadata.csv per session
├── scripts/
│   ├── utils.py               ← shared config + auth helpers
│   ├── setup_sheets.py        ← one-time sheet initialisation
│   └── ingest.py              ← bulk ingest a session folder
└── requirements.txt
```

---

## Deduplication

Uses CLIP (local, free) to generate image embeddings and find visually similar pairs.
Embeddings are cached in `data/` after the first run so subsequent runs are instant.

```bash
# First run — downloads CLIP model (~340 MB), then embeds all packet photos
python scripts/deduplicate.py

# Lower the threshold to catch more candidates (default: 0.92)
python scripts/deduplicate.py --threshold 0.88

# Rebuild the embedding cache after adding new packets
python scripts/deduplicate.py --rebuild-cache
```

For each flagged pair the script prints both packets' metadata and prompts:

- `y` — mark packet B as `duplicate` in the sheet
- `n` — skip this pair
- `s` — stop the review session

## Sorting

Re-orders all rows in the sheet by **Shape → Sugar Type → Country → Brand (A–Z)**.

```bash
python scripts/sort_collection.py
```

Safe to re-run at any time — the header row is never touched.

---

---

## Mobile Recognition

Uses Gemini 2.0 Flash (free tier: 1,500 requests/day) to identify a packet from a phone photo
and look it up in the collection.

### Mobile Recognition Setup

Add your Gemini API key to `config/config.yaml`:

```yaml
gemini:
  api_key: "YOUR_KEY"  # https://aistudio.google.com/apikey
```

Install Cycle 3 dependencies (if not already done):

```bash
pip install fastapi "uvicorn[standard]" google-generativeai
```

### Run the server

```bash
cd sugar_packets
source .venv/bin/activate
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

Find your Mac's local IP address:

```bash
ipconfig getifaddr en0
```

The API is now reachable at `http://<YOUR_MAC_IP>:8000` on your local network.

### API endpoints

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/health` | Liveness check |
| POST | `/lookup` | Base64 photo -> match or "not found" |
| POST | `/add` | Add a new packet directly to the sheet |

### iOS Shortcut setup

1. Open the **Shortcuts** app on your iPhone
2. Tap **+** to create a new shortcut, name it `Sugar Lookup`
3. Add these actions in order:

| Step | Action | Settings |
| ---- | ------ | -------- |
| 1 | **Take Photo** | Single photo |
| 2 | **Encode Media** | Base64, store as `Encoded Image` |
| 3 | **Make Dictionary** | Key: `image_b64`, Value: `Encoded Image` |
| 4 | **Get Contents of URL** | URL: `http://<YOUR_MAC_IP>:8000/lookup` · Method: POST · Body: JSON · Content: dictionary from step 3 |
| 5 | **Get Dictionary Value** | Key: `found`, from step 4 result |
| 6 | **If** | `found` equals `1` |
| 7 | (If true) **Get Dictionary Value** | Key: `packet`, then get `brand` and `country` |
| 8 | (If true) **Show Alert** | `Already in your collection: [brand] ([country])` |
| 9 | (Otherwise) **Show Alert** | `Not in your collection` |

### Hosting guide

#### Option A — Local Mac (simplest)

Run `uvicorn` as shown above. Both your Mac and iPhone must be on the same Wi-Fi network.
The shortcut stops working when your Mac is off or asleep.

#### Option B — fly.io free tier (always-on)

```bash
brew install flyctl
cd sugar_packets
fly launch          # follow prompts, choose free tier
fly secrets set GEMINI_API_KEY=your_key
fly deploy
```

Update the Shortcut URL to your fly.io domain (`https://your-app.fly.dev/lookup`).

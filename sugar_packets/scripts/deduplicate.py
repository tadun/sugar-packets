"""
Find visually similar packets using CLIP embeddings and flag duplicates.

Usage (from sugar_packets/):
    python scripts/deduplicate.py [--threshold 0.92] [--rebuild-cache]

On the first run, CLIP (~340 MB) downloads automatically.
Embeddings are cached in data/ so subsequent runs are instant.
"""
import argparse
import io
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import open_clip  # type: ignore
import torch
from PIL import Image
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).parent))
import gspread
from googleapiclient.discovery import build  # type: ignore
from googleapiclient.http import MediaIoBaseDownload  # type: ignore
from utils import get_credentials, load_config

DATA_DIR = Path(__file__).parent.parent / "data"
EMBEDDINGS_FILE = DATA_DIR / "embeddings.npy"
INDEX_FILE = DATA_DIR / "index.json"
MODEL_NAME, PRETRAINED = "ViT-B-32", "openai"


def _load_clip():
    print("Loading CLIP model (downloads ~340 MB on first run)...")
    model, _, preprocess = open_clip.create_model_and_transforms(MODEL_NAME, pretrained=PRETRAINED)
    model.eval()
    return model, preprocess


def _embed(model, preprocess, img_path: Path) -> np.ndarray:
    img = preprocess(Image.open(img_path).convert("RGB")).unsqueeze(0)
    with torch.no_grad():
        feat = model.encode_image(img)
        feat /= feat.norm(dim=-1, keepdim=True)
    return feat.cpu().numpy()[0]


def _file_id(url: str) -> str:
    return url.split("/d/")[1].split("/")[0]


def _download(drive, file_id: str, dest: Path) -> bool:
    try:
        request = drive.files().get_media(fileId=file_id)
        buf = io.BytesIO()
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        dest.write_bytes(buf.getvalue())
        return True
    except Exception as e:
        print(f"  WARNING: download failed ({file_id}): {e}")
        return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--threshold", type=float, default=0.92,
                        help="Cosine similarity threshold (default: 0.92)")
    parser.add_argument("--rebuild-cache", action="store_true",
                        help="Recompute all embeddings even if cache exists")
    args = parser.parse_args()

    config = load_config()
    g = config["google"]
    creds = get_credentials(g["credentials_file"])

    gc = gspread.authorize(creds)
    ws = gc.open_by_key(g["sheet_id"]).sheet1

    records = ws.get_all_records()
    active = [r for r in records if str(r.get("Status", "")).lower() == "active"]
    print(f"Loaded {len(active)} active packets.")

    DATA_DIR.mkdir(exist_ok=True)

    need_build = args.rebuild_cache or not EMBEDDINGS_FILE.exists() or not INDEX_FILE.exists()

    if need_build:
        drive = build("drive", "v3", credentials=creds)
        model, preprocess = _load_clip()
        emb_list, index = [], []

        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            for row in tqdm(active, desc="Embedding packets"):
                url = str(row.get("Front Photo URL", ""))
                if not url or "/d/" not in url:
                    continue
                img_path = tmp / f"{row['ID']}.jpg"
                if not _download(drive, _file_id(url), img_path):
                    continue
                emb_list.append(_embed(model, preprocess, img_path))
                index.append({
                    "id": str(row["ID"]),
                    "brand": str(row.get("Brand", "")),
                    "country": str(row.get("Country", "")),
                    "sugar_type": str(row.get("Sugar Type", "")),
                    "shape": str(row.get("Shape", "")),
                })

        np.save(EMBEDDINGS_FILE, np.array(emb_list))
        INDEX_FILE.write_text(json.dumps(index, indent=2))
        print(f"Cached {len(index)} embeddings → data/")

    embeddings = np.load(EMBEDDINGS_FILE)
    index = json.loads(INDEX_FILE.read_text())
    print(f"Comparing {len(index)} packets (threshold: {args.threshold})...")

    # Vectorised pairwise cosine similarity (embeddings are already L2-normalised)
    n = len(index)
    candidates = []
    for i in range(n):
        sims = embeddings[i] @ embeddings[i + 1:].T
        for offset, sim in enumerate(sims):
            if sim >= args.threshold:
                candidates.append((float(sim), i, i + 1 + offset))

    candidates.sort(reverse=True)
    print(f"Found {len(candidates)} candidate pair(s).\n")

    if not candidates:
        print("No duplicates found. Try lowering --threshold if expected.")
        return

    all_rows = ws.get_all_values()
    header = all_rows[0]
    id_col = header.index("ID")
    status_col = header.index("Status") + 1  # 1-indexed for update_cell

    def _sheet_row(pid: str) -> int:
        for i, r in enumerate(all_rows[1:], start=2):
            if r[id_col] == pid:
                return i
        return -1

    marked, skipped = 0, 0
    for sim, i, j in candidates:
        a, b = index[i], index[j]
        print(f"{'─' * 58}")
        print(f"Similarity : {sim:.3f}")
        print(f"  A [{a['id']}]  {a['brand']} · {a['country']} · {a['sugar_type']} · {a['shape']}")
        print(f"  B [{b['id']}]  {b['brand']} · {b['country']} · {b['sugar_type']} · {b['shape']}")
        choice = input("Mark B as duplicate of A? [y / n / s=stop] › ").strip().lower()
        if choice == "y":
            row_num = _sheet_row(b["id"])
            if row_num > 0:
                ws.update_cell(row_num, status_col, "duplicate")
                print(f"  ✓ {b['id']} marked as duplicate.")
                marked += 1
        elif choice == "s":
            break
        else:
            skipped += 1

    print(f"\nDone — {marked} marked as duplicate, {skipped} skipped.")


if __name__ == "__main__":
    main()

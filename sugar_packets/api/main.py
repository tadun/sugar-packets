"""
Mobile recognition API: photo -> Gemini 2.0 Flash description -> sheet lookup.

Usage (from sugar_packets/):
    uvicorn api.main:app --host 0.0.0.0 --port 8000

Set your Mac's local IP as the base URL in the iOS Shortcut.
Endpoints:
    GET  /health  -- liveness check
    POST /lookup  -- base64 photo -> match or "not found"
    POST /add     -- add a new packet directly to the sheet
"""
import base64
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import gspread
import yaml
from fastapi import FastAPI, HTTPException
from google.generativeai import GenerativeModel, configure  # type: ignore
from google.oauth2.service_account import Credentials  # type: ignore[import-untyped]
from gspread.utils import ValueInputOption
from pydantic import BaseModel

_CONFIG_PATH = Path(__file__).parent.parent / "config" / "config.yaml"
_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)  # type: ignore[no-any-return]


def _get_creds(credentials_file: str) -> Credentials:
    return Credentials.from_service_account_file(credentials_file, scopes=_SCOPES)

app = FastAPI(title="Sugar Packet Lookup")

# Module-level cache — single worker only
_ws_cache: gspread.Worksheet | None = None


def _get_ws() -> gspread.Worksheet:
    global _ws_cache
    if _ws_cache is None:
        cfg = _load_config()
        g = cfg["google"]
        gc = gspread.authorize(_get_creds(g["credentials_file"]))
        _ws_cache = gc.open_by_key(g["sheet_id"]).sheet1
    return _ws_cache


def _describe_packet(api_key: str, image_bytes: bytes) -> dict[str, Any]:
    """Return Gemini's structured extraction of the packet image."""
    configure(api_key=api_key)
    model = GenerativeModel("gemini-2.0-flash")
    prompt = (
        "Analyze this sugar packet photo. "
        'Return ONLY a JSON object with keys: "brand" (brand or manufacturer name), '
        '"country" (country of origin, empty string if unknown), '
        '"sugar_type" (one of: white, brown, raw, sweetener, other), '
        '"shape" (one of: rectangle, square, tube, pillow, sachet, other). '
        "No markdown, no explanation — valid JSON only."
    )
    response = model.generate_content(
        [prompt, {"mime_type": "image/jpeg", "data": image_bytes}]
    )
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", response.text.strip(), flags=re.MULTILINE).strip()
    return json.loads(text)  # type: ignore[no-any-return]


def _score(row: dict[str, Any], extracted: dict[str, Any]) -> float:
    """Score how well a sheet row matches the extracted packet info (0–1)."""
    brand_e = extracted.get("brand", "").lower()
    brand_r = str(row.get("Brand", "")).lower()
    country_e = extracted.get("country", "").lower()
    country_r = str(row.get("Country", "")).lower()
    type_e = extracted.get("sugar_type", "").lower()
    type_r = str(row.get("Sugar Type", "")).lower()
    shape_e = extracted.get("shape", "").lower()
    shape_r = str(row.get("Shape", "")).lower()

    score = 0.0
    if brand_e and brand_r and (brand_e in brand_r or brand_r in brand_e):
        score += 0.50
    if country_e and country_r and (country_e in country_r or country_r in country_e):
        score += 0.25
    if type_e and type_r and type_e == type_r:
        score += 0.15
    if shape_e and shape_r and shape_e == shape_r:
        score += 0.10
    return score


# ---------- request / response models ----------

class LookupRequest(BaseModel):
    image_b64: str


class LookupResponse(BaseModel):
    found: bool
    confidence: float = 0.0
    packet: dict[str, str] | None = None
    extracted: dict[str, str] = {}


class AddRequest(BaseModel):
    brand: str
    country: str = ""
    sugar_type: str = ""
    shape: str = ""
    year: str = ""
    notes: str = ""


# ---------- endpoints ----------

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/lookup", response_model=LookupResponse)
def lookup(req: LookupRequest) -> LookupResponse:
    cfg = _load_config()
    api_key: str = cfg.get("gemini", {}).get("api_key", "")
    if not api_key:
        raise HTTPException(status_code=500, detail="Gemini API key not set in config/config.yaml.")

    try:
        image_bytes = base64.b64decode(req.image_b64)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 image data.")

    try:
        extracted = _describe_packet(api_key, image_bytes)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Gemini error: {exc}")

    ws = _get_ws()
    records = ws.get_all_records()
    active = [r for r in records if str(r.get("Status", "")).lower() == "active"]

    if not active:
        return LookupResponse(found=False, extracted=extracted)

    best_row, best_score = max(
        ((r, _score(r, extracted)) for r in active), key=lambda x: x[1]
    )

    if best_score >= 0.5:
        return LookupResponse(
            found=True,
            confidence=round(best_score, 2),
            packet={
                "id": str(best_row.get("ID", "")),
                "brand": str(best_row.get("Brand", "")),
                "country": str(best_row.get("Country", "")),
                "sugar_type": str(best_row.get("Sugar Type", "")),
                "shape": str(best_row.get("Shape", "")),
                "front_url": str(best_row.get("Front Photo URL", "")),
                "notes": str(best_row.get("Notes", "")),
            },
            extracted=extracted,
        )

    return LookupResponse(found=False, confidence=round(best_score, 2), extracted=extracted)


@app.post("/add", status_code=201)
def add(req: AddRequest) -> dict[str, str]:
    ws = _get_ws()
    packet_id = uuid.uuid4().hex[:8].upper()
    today = datetime.now(tz=timezone.utc).date().isoformat()
    ws.append_rows(
        [[packet_id, req.brand, req.country, req.sugar_type, req.shape,
          req.year, "", "", req.notes, "active", today]],
        value_input_option=ValueInputOption.user_entered,
    )
    return {"id": packet_id, "status": "added"}

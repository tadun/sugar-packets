from pathlib import Path
from typing import Optional

import yaml  # type: ignore[import-untyped]
from google.oauth2.service_account import Credentials

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

_REPO_ROOT = Path(__file__).parent.parent


def load_config(path: Optional[Path] = None) -> dict:
    if path is None:
        path = _REPO_ROOT / "config" / "config.yaml"
    with open(path) as f:
        return yaml.safe_load(f)


def get_credentials(credentials_file: str) -> Credentials:
    return Credentials.from_service_account_file(credentials_file, scopes=SCOPES)

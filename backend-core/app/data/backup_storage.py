"""Data layer: where backup snapshots are saved (Task #210).

Each snapshot is a JSON file in a local folder (BACKUP_DIR). When BACKUP_OFFSITE is on,
the same file is also sent to the separate backup project (backup_offsite.py).
"""
import json
import os
from pathlib import Path


def _backup_dir() -> Path:
    folder = Path(os.getenv("BACKUP_DIR", "backups"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def to_bytes(snapshot: dict) -> bytes:
    # default=str: rows read straight from Postgres (psycopg) contain uuid and datetime
    # objects, which json cannot write by itself. They are saved as text, the same
    # form the REST API returns, so the restore SQL handles both the same way.
    return json.dumps(snapshot, ensure_ascii=False, indent=2, default=str).encode("utf-8")


def save_snapshot(snapshot: dict, file_name: str) -> str:
    """Write the snapshot as a readable JSON file and return its path."""
    path = _backup_dir() / file_name
    path.write_bytes(to_bytes(snapshot))
    return str(path)

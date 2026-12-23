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
    return json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")


def save_snapshot(snapshot: dict, file_name: str) -> str:
    """Write the snapshot as a readable JSON file and return its path."""
    path = _backup_dir() / file_name
    path.write_bytes(to_bytes(snapshot))
    return str(path)

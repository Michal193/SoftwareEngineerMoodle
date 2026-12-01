"""Data layer: where backup snapshots are saved (Task #210).

For now each snapshot is a JSON file in a local folder (BACKUP_DIR).
Later this file will send the snapshot to a separate cloud destination;
the service layer will not need to change.
"""
import json
import os
from pathlib import Path


def _backup_dir() -> Path:
    folder = Path(os.getenv("BACKUP_DIR", "backups"))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_snapshot(snapshot: dict, file_name: str) -> str:
    """Write the snapshot as a readable JSON file and return its path."""
    path = _backup_dir() / file_name
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)

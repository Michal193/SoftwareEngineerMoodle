"""Business layer for daily backups (User Story #111, Task #210).

A backup is a "snapshot": all rows of every table in BACKUP_TABLES,
taken at one moment and saved by the data layer (backup_storage).
"""
from datetime import datetime, timezone

from app.data import backup_storage
from app.data import supabase_client as db

# Tables to back up. Add "users" here once the users table exists (Task #220).
BACKUP_TABLES = ["infra_checks"]


def create_snapshot(tables: list[str] | None = None) -> dict:
    """Read all rows of each table. Nothing is written yet."""
    tables = tables or BACKUP_TABLES
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tables": {name: db.select(name, "select=*") for name in tables},
    }


def run_backup(tables: list[str] | None = None) -> dict:
    """Take a snapshot, save it, and return a short summary."""
    snapshot = create_snapshot(tables)
    # 2026-12-01T10:15:30 -> 2026-12-01T10-15-30 (":" is not allowed in Windows file names)
    stamp = snapshot["created_at"][:19].replace(":", "-")
    file_path = backup_storage.save_snapshot(snapshot, f"backup_{stamp}.json")
    return {
        "file": file_path,
        "created_at": snapshot["created_at"],
        "rows_per_table": {name: len(rows) for name, rows in snapshot["tables"].items()},
    }

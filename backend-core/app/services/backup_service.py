"""Business layer for daily backups (User Story #111, Task #210).

A backup is a "snapshot": all rows of every table in BACKUP_TABLES,
taken at one moment and saved by the data layer (backup_storage).
"""
from datetime import datetime, timezone

from app.data import backup_offsite, backup_storage
from app.data import supabase_client as db

# Tables to back up. Add "profiles" once the backend can read all of it
# (blocked by profiles RLS, see docs/backup.md).
BACKUP_TABLES = ["infra_checks"]

# A table is read page by page in a stable order, by a unique column.
# That column is "id", except for tables whose key has another name.
ORDER_COLUMNS = {"login_attempts": "user_id"}

# Supabase returns at most 1,000 rows per request, so a table is read page by page.
PAGE_SIZE = 1000


def order_column(table: str) -> str:
    """The unique column that keeps the pages in a stable order."""
    return ORDER_COLUMNS.get(table, "id")


def read_all_rows(table: str) -> list[dict]:
    """Read EVERY row of a table, PAGE_SIZE rows at a time, in a stable order (see order_column).

    Without paging, a table with more than 1,000 rows would be cut silently,
    and a backup that is missing rows without any error is worse than no backup.
    """
    rows: list[dict] = []
    while True:
        page = db.select(table, f"select=*&order={order_column(table)}.asc&limit={PAGE_SIZE}&offset={len(rows)}")
        rows.extend(page)
        if len(page) < PAGE_SIZE:   # the last page is not full -> we have everything
            return rows


def create_snapshot(tables: list[str] | None = None) -> dict:
    """Read all rows of each table. Nothing is written yet."""
    tables = tables or BACKUP_TABLES
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tables": {name: read_all_rows(name) for name in tables},
    }


def run_backup(tables: list[str] | None = None) -> dict:
    """Take a snapshot, save it locally, send a copy off-site (if on), and return a short summary.

    The local file is written first, so a failed upload never loses the backup itself.
    A failed upload still raises, so the nightly job logs it as an error.
    """
    snapshot = create_snapshot(tables)
    # 2026-12-01T10:15:30 -> 2026-12-01T10-15-30 (":" is not allowed in Windows file names)
    stamp = snapshot["created_at"][:19].replace(":", "-")
    file_name = f"backup_{stamp}.json"
    file_path = backup_storage.save_snapshot(snapshot, file_name)
    offsite = None
    if backup_offsite.is_enabled():
        offsite = backup_offsite.upload(backup_storage.to_bytes(snapshot), file_name)
    return {
        "file": file_path,
        "offsite": offsite,
        "created_at": snapshot["created_at"],
        "rows_per_table": {name: len(rows) for name, rows in snapshot["tables"].items()},
    }

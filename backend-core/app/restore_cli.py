"""Make the restore SQL for a backup file (AB#216).

Run inside the backend-core container:
    docker compose exec backend-core python -m app.restore_cli backups/backup_2026-12-16T01-00-00.json

It writes backups/restore_2026-12-16T01-00-00.sql next to the backup (git-ignored,
because it contains user data) and prints what is inside.
"""
import sys
from pathlib import Path

from app.services import restore_service


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python -m app.restore_cli <backup file.json>")
        return 2
    source = Path(argv[1])
    try:
        snapshot = restore_service.load_snapshot(source)
    except (OSError, restore_service.InvalidBackup) as e:
        print(f"cannot use this backup: {e}")
        return 1

    target = source.with_name(source.stem.replace("backup_", "restore_", 1) + ".sql")
    target.write_text(restore_service.snapshot_to_sql(snapshot), encoding="utf-8")

    print(f"restore script: {target}")
    print(f"backup taken at (UTC): {snapshot['created_at']}")
    for name, rows in snapshot["tables"].items():
        print(f"  {name}: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

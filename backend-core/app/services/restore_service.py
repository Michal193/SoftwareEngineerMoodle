"""Restore drill for the daily backup (Story 111, Task AB#216).

Story 111 AC: after a full crash, recovery takes at most 4 hours (RTO) and at
most the last 24 hours of data may be lost (RPO).

How a restore works here: this module turns a backup file (made by
backup_service) into a SQL script. An admin runs that script in the Supabase
SQL Editor of the environment being restored (a TEST environment for the drill).
This code never connects to a database, so it cannot overwrite live data by
mistake. See docs/restore-drill.md for the drill steps.
"""
import json
import re
from datetime import datetime
from pathlib import Path

RTO_LIMIT_HOURS = 4    # max time to get the system back after a crash
RPO_LIMIT_HOURS = 24   # max age of the data we fall back to

_TABLE_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


class InvalidBackup(ValueError):
    """The file is not a backup made by backup_service, or it is damaged."""


def validate_snapshot(snapshot: dict) -> None:
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("tables"), dict):
        raise InvalidBackup('a backup must have "created_at" and "tables"')
    try:
        datetime.fromisoformat(snapshot["created_at"])
    except (KeyError, TypeError, ValueError):
        raise InvalidBackup('"created_at" is missing or is not a date and time') from None
    for name, rows in snapshot["tables"].items():
        # Table names go into the SQL text, so only plain names are allowed
        if not _TABLE_NAME.match(name):
            raise InvalidBackup(f"invalid table name in backup: {name!r}")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise InvalidBackup(f'rows of "{name}" must be a list of objects')


def load_snapshot(path) -> dict:
    try:
        snapshot = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise InvalidBackup(f"the file is not valid JSON: {e}") from None
    validate_snapshot(snapshot)
    return snapshot


def _dollar_quoted(text: str) -> str:
    """Put text inside $tag$...$tag$ quotes, with a tag that does not appear in the text."""
    tag, n = "backup", 0
    while f"${tag}$" in text:
        n += 1
        tag = f"backup{n}"
    return f"${tag}${text}${tag}$"


def _move_id_counter_sql(name: str) -> str:
    """SQL that moves the id counter past the restored ids.

    Only tables with a numeric "id" that has a counter (identity/serial) need it.
    Other tables are skipped safely: no "id" column (login_attempts), or an "id"
    without a counter (assignments, where id is text). The SQL runs through
    "execute", so PostgreSQL does not check max(id) for a table that has no such id.
    """
    return (
        "do $restore$ declare seq text; begin\n"
        "  if exists (select 1 from information_schema.columns\n"
        f"             where table_schema = 'public' and table_name = '{name}' and column_name = 'id') then\n"
        f"    seq := pg_get_serial_sequence('public.{name}', 'id');\n"
        "    if seq is not null then\n"
        f"      execute format('select setval(%L, greatest((select max(id) from public.{name}), 1))', seq);\n"
        "    end if;\n"
        "  end if;\n"
        "end $restore$;"
    )


def snapshot_to_sql(snapshot: dict, tables: list[str] | None = None) -> str:
    """SQL that puts the rows of the backup back into their tables.

    - Runs as one transaction: all tables are restored, or nothing is.
    - Rows keep their original ids (overriding system value).
    - Rows that already exist are left untouched (on conflict do nothing),
      so running the script twice does not create duplicates.
    - The id counter is moved past the restored ids, so new rows do not collide
      (tables without a numeric id counter are skipped, see _move_id_counter_sql).
    """
    validate_snapshot(snapshot)
    names = tables or list(snapshot["tables"])
    missing = [n for n in names if n not in snapshot["tables"]]
    if missing:
        raise InvalidBackup(f"tables not in this backup: {', '.join(missing)}")

    lines = [
        "-- Restore script made from a backup (AB#216). Run it in the Supabase SQL Editor",
        "-- of the environment you are restoring. Use a TEST environment for the drill.",
        f"-- Backup taken at (UTC): {snapshot['created_at']}",
        "begin;",
    ]
    for name in names:
        rows = snapshot["tables"][name]
        if not rows:
            lines.append(f"-- {name}: no rows in the backup")
            continue
        payload = json.dumps(rows, ensure_ascii=False)
        lines += [
            f"-- {name}: {len(rows)} rows",
            f"insert into public.{name} overriding system value",
            f"  select * from jsonb_populate_recordset(null::public.{name}, {_dollar_quoted(payload)}::jsonb)",
            "  on conflict do nothing;",
            _move_id_counter_sql(name),
        ]
    lines.append("commit;")
    return "\n".join(lines) + "\n"


def rpo_hours(backup_created_at: str, crash_time: datetime) -> float:
    """How many hours of data are lost: from the backup until the crash."""
    created = datetime.fromisoformat(backup_created_at)
    return round((crash_time - created).total_seconds() / 3600, 2)


def check_objectives(rto_hours: float, rpo_hours: float) -> dict:
    """Compare a drill's measurements with the limits of Story 111."""
    return {
        "rto_hours": rto_hours, "rto_limit": RTO_LIMIT_HOURS, "rto_ok": rto_hours <= RTO_LIMIT_HOURS,
        "rpo_hours": rpo_hours, "rpo_limit": RPO_LIMIT_HOURS, "rpo_ok": rpo_hours <= RPO_LIMIT_HOURS,
    }


def verify_restore(snapshot: dict, restored_counts: dict[str, int]) -> list[str]:
    """After the restore: every table must have at least as many rows as the backup."""
    problems = []
    for name, rows in snapshot["tables"].items():
        found = restored_counts.get(name)
        if found is None:
            problems.append(f"{name}: not checked")
        elif found < len(rows):
            problems.append(f"{name}: {found} rows after restore, backup has {len(rows)}")
    return problems

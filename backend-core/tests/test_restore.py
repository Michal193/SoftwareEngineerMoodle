"""Tests for AB#216: turning a backup into restore SQL, and checking the drill (RTO/RPO).
The SQL itself was also run on a real PostgreSQL (see docs/restore-drill.md)."""
import json
import re
from datetime import datetime, timezone

import pytest

from app import restore_cli
from app.services import restore_service
from app.services.restore_service import InvalidBackup

SNAPSHOT = {
    "created_at": "2026-12-16T01:00:00+00:00",
    "tables": {
        "infra_checks": [
            {"id": 1, "message": "שלום", "author": "מיכל", "created_at": "2026-11-28T19:31:32+00:00"},
            {"id": 7, "message": "it's $backup$ tricky", "author": "x", "created_at": "2026-11-30T10:05:21+00:00"},
        ],
        "empty_table": [],
    },
}


def payload_of(sql: str, table: str) -> list:
    """Read back the JSON rows that the SQL inserts into a table."""
    m = re.search(rf"null::public\.{table}, \$(\w+)\$(.*?)\$\1\$::jsonb", sql, re.S)
    return json.loads(m.group(2))


# ---------- snapshot_to_sql ----------

def test_sql_restores_every_row_unchanged():
    sql = restore_service.snapshot_to_sql(SNAPSHOT)
    assert payload_of(sql, "infra_checks") == SNAPSHOT["tables"]["infra_checks"]


def test_sql_is_one_transaction_keeps_ids_and_skips_existing_rows():
    sql = restore_service.snapshot_to_sql(SNAPSHOT)
    assert sql.splitlines()[3] == "begin;" and sql.rstrip().endswith("commit;")
    assert "overriding system value" in sql      # original ids are kept
    assert "on conflict do nothing" in sql       # running twice adds no duplicates
    assert "pg_get_serial_sequence('public.infra_checks', 'id')" in sql   # id counter moves on


def test_id_counter_step_is_safe_for_tables_without_a_numeric_id():
    """login_attempts has no "id" column and assignments has a text id.
    The counter step must check first, and run max(id) only through execute."""
    snapshot = {"created_at": "2026-12-16T01:00:00+00:00",
                "tables": {"login_attempts": [{"user_id": "u1", "failed_count": 2}],
                           "assignments": [{"id": "a-1", "title": "תרגיל 1"}]}}
    sql = restore_service.snapshot_to_sql(snapshot)
    assert "column_name = 'id'" in sql                  # checks that an id column exists
    assert "if seq is not null" in sql                  # and that it has a counter
    assert "\nselect setval" not in sql                 # no direct setval that would fail
    assert sql.count("do $restore$") == 2


def test_text_that_looks_like_the_quote_tag_does_not_break_the_sql():
    sql = restore_service.snapshot_to_sql(SNAPSHOT)
    # the data contains "$backup$", so another tag must be used around it
    assert "$backup1$" in sql
    assert payload_of(sql, "infra_checks")[1]["message"] == "it's $backup$ tricky"


def test_empty_table_gets_no_insert():
    sql = restore_service.snapshot_to_sql(SNAPSHOT)
    assert "-- empty_table: no rows in the backup" in sql
    assert "public.empty_table" not in sql


def test_restore_only_chosen_tables():
    sql = restore_service.snapshot_to_sql(SNAPSHOT, tables=["empty_table"])
    assert "public.infra_checks" not in sql


def test_asking_for_a_table_that_is_not_in_the_backup_fails():
    with pytest.raises(InvalidBackup):
        restore_service.snapshot_to_sql(SNAPSHOT, tables=["profiles"])


# ---------- validation ----------

@pytest.mark.parametrize("bad", [
    {"tables": {}},                                                   # no created_at
    {"created_at": "yesterday", "tables": {}},                        # not a date
    {"created_at": "2026-12-16T01:00:00+00:00"},                      # no tables
    {"created_at": "2026-12-16T01:00:00+00:00", "tables": {"x": "rows"}},
    {"created_at": "2026-12-16T01:00:00+00:00", "tables": {"x": [1, 2]}},
])
def test_damaged_backup_is_rejected(bad):
    with pytest.raises(InvalidBackup):
        restore_service.validate_snapshot(bad)


def test_table_name_cannot_inject_sql():
    bad = {"created_at": "2026-12-16T01:00:00+00:00",
           "tables": {"infra_checks; drop table profiles": []}}
    with pytest.raises(InvalidBackup):
        restore_service.snapshot_to_sql(bad)


# ---------- RTO / RPO ----------

def test_rpo_is_time_from_backup_to_crash():
    crash = datetime(2026, 12, 16, 13, 0, tzinfo=timezone.utc)
    assert restore_service.rpo_hours("2026-12-16T01:00:00+00:00", crash) == 12.0


def test_objectives_of_story_111():
    ok = restore_service.check_objectives(rto_hours=0.5, rpo_hours=12)
    assert ok["rto_ok"] and ok["rpo_ok"]
    late = restore_service.check_objectives(rto_hours=5, rpo_hours=30)
    assert not late["rto_ok"] and not late["rpo_ok"]
    edge = restore_service.check_objectives(rto_hours=4, rpo_hours=24)   # exactly the limit is OK
    assert edge["rto_ok"] and edge["rpo_ok"]


def test_verify_restore_finds_missing_rows():
    assert restore_service.verify_restore(SNAPSHOT, {"infra_checks": 2, "empty_table": 0}) == []
    problems = restore_service.verify_restore(SNAPSHOT, {"infra_checks": 1})
    assert "infra_checks: 1 rows after restore, backup has 2" in problems
    assert "empty_table: not checked" in problems


# ---------- command line ----------

def test_cli_writes_restore_sql_next_to_the_backup(tmp_path, capsys):
    backup = tmp_path / "backup_2026-12-16T01-00-00.json"
    backup.write_text(json.dumps(SNAPSHOT, ensure_ascii=False), encoding="utf-8")

    assert restore_cli.main(["restore_cli", str(backup)]) == 0

    sql_file = tmp_path / "restore_2026-12-16T01-00-00.sql"
    assert payload_of(sql_file.read_text(encoding="utf-8"), "infra_checks")[0]["message"] == "שלום"
    assert "infra_checks: 2 rows" in capsys.readouterr().out


def test_cli_refuses_a_damaged_file(tmp_path, capsys):
    bad = tmp_path / "backup_bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert restore_cli.main(["restore_cli", str(bad)]) == 1
    assert "cannot use this backup" in capsys.readouterr().out
    assert not list(tmp_path.glob("restore_*.sql"))

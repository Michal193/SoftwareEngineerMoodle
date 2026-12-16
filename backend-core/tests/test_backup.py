"""Tests for the backup feature (Task #210). Supabase is replaced by fake data,
so the tests never touch the real database."""
import json

from fastapi.testclient import TestClient

from app import backup_cli
from app.main import app
from app.services import backup_service

client = TestClient(app)

FAKE_ROWS = {"infra_checks": [{"id": 1, "message": "שלום"}, {"id": 2, "message": "test"}]}


def fake_select(table, query="select=*"):
    """Fake Supabase: respects limit/offset and, like the real one, never returns more than 1,000 rows."""
    params = dict(part.split("=", 1) for part in query.split("&"))
    offset, limit = int(params.get("offset", 0)), min(int(params.get("limit", 1000)), 1000)
    return FAKE_ROWS.get(table, [])[offset:offset + limit]


def test_snapshot_contains_all_rows(monkeypatch):
    monkeypatch.setattr(backup_service.db, "select", fake_select)
    snapshot = backup_service.create_snapshot(["infra_checks"])
    assert snapshot["tables"]["infra_checks"] == FAKE_ROWS["infra_checks"]
    assert "created_at" in snapshot


def test_big_table_is_read_completely_not_cut_at_1000(monkeypatch):
    big = [{"id": i} for i in range(1, 2501)]          # 2,500 rows = 3 pages
    monkeypatch.setitem(FAKE_ROWS, "big_table", big)
    monkeypatch.setattr(backup_service.db, "select", fake_select)
    rows = backup_service.read_all_rows("big_table")
    assert len(rows) == 2500
    assert rows == big                                  # nothing missing, nothing twice


def test_exactly_one_full_page_stops(monkeypatch):
    monkeypatch.setitem(FAKE_ROWS, "full_page", [{"id": i} for i in range(1000)])
    monkeypatch.setattr(backup_service.db, "select", fake_select)
    assert len(backup_service.read_all_rows("full_page")) == 1000


def test_there_is_no_http_endpoint_for_backup():
    """Until the admin check exists (AB#240), a backup must not be startable over HTTP."""
    assert client.post("/api/core/backup/run").status_code == 404


def test_cli_writes_json_file(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.setattr(backup_service.db, "select", fake_select)

    assert backup_cli.main() == 0

    assert "infra_checks: 2 rows" in capsys.readouterr().out
    files = list(tmp_path.glob("backup_*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["tables"]["infra_checks"][0]["message"] == "שלום"


def test_cli_without_keys_fails_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    assert backup_cli.main() == 1
    assert list(tmp_path.glob("backup_*.json")) == []

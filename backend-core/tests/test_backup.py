"""Tests for the backup feature (Task #210). Supabase is replaced by fake data,
so the tests never touch the real database."""
import json

from fastapi.testclient import TestClient

from app.main import app
from app.services import backup_service

client = TestClient(app)

FAKE_ROWS = {"infra_checks": [{"id": 1, "message": "שלום"}, {"id": 2, "message": "test"}]}


def fake_select(table, query="select=*"):
    return FAKE_ROWS.get(table, [])


def test_snapshot_contains_all_rows(monkeypatch):
    monkeypatch.setattr(backup_service.db, "select", fake_select)
    snapshot = backup_service.create_snapshot(["infra_checks"])
    assert snapshot["tables"]["infra_checks"] == FAKE_ROWS["infra_checks"]
    assert "created_at" in snapshot


def test_backup_endpoint_writes_json_file(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.setattr(backup_service.db, "select", fake_select)

    r = client.post("/api/core/backup/run")

    assert r.status_code == 200
    assert r.json()["rows_per_table"] == {"infra_checks": 2}
    files = list(tmp_path.glob("backup_*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["tables"]["infra_checks"][0]["message"] == "שלום"


def test_backup_without_keys_returns_503(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    assert client.post("/api/core/backup/run").status_code == 503

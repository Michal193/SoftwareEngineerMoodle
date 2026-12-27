"""Tests for the off-site copy of each backup (AB#210): a separate Supabase backup project.
The backup project is replaced by fakes, so the tests never touch the network."""
import json

import httpx
import pytest

from app import backup_cli
from app.data import backup_offsite
from app.services import backup_service

SETTINGS = {"BACKUP_OFFSITE": "supabase", "BACKUP_SUPABASE_URL": "https://backup.example.co/",
            "BACKUP_SUPABASE_KEY": "anon-key", "BACKUP_WRITER_EMAIL": "writer@example.com",
            "BACKUP_WRITER_PASSWORD": "test-only-password"}
ROWS = {"infra_checks": [{"id": 1, "message": "שלום"}]}


def fake_select(table, query="select=*"):
    return ROWS.get(table, [])


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(backup_service.db, "select", fake_select)
    return tmp_path


class FakeBackupProject:
    """Records the calls; answers like Supabase Auth and Storage."""
    def __init__(self, sign_in_status=200, upload_status=200):
        self.sign_in_status, self.upload_status, self.calls = sign_in_status, upload_status, []

    def post(self, url, headers=None, params=None, json=None, content=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "params": params, "json": json, "content": content})
        if "/auth/v1/token" in url:
            body = {"access_token": "writer-jwt"} if self.sign_in_status == 200 else {"error": "bad"}
            return httpx.Response(self.sign_in_status, json=body)
        return httpx.Response(self.upload_status, json={"Key": "backups/x"})


def test_offsite_is_off_by_default(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    monkeypatch.delenv("BACKUP_OFFSITE", raising=False)
    monkeypatch.setattr(backup_service.db, "select", fake_select)
    called = []
    monkeypatch.setattr(backup_offsite.httpx, "post", lambda *a, **k: called.append(1))
    result = backup_service.run_backup()
    assert result["offsite"] is None and called == []
    assert len(list(tmp_path.glob("backup_*.json"))) == 1


def test_backup_is_uploaded_with_the_writer_token_not_a_service_key(configured, monkeypatch):
    project = FakeBackupProject()
    monkeypatch.setattr(backup_offsite.httpx, "post", project.post)

    result = backup_service.run_backup()

    sign_in, upload = project.calls
    assert sign_in["url"] == "https://backup.example.co/auth/v1/token"
    assert sign_in["params"] == {"grant_type": "password"}
    assert sign_in["json"] == {"email": "writer@example.com", "password": "test-only-password"}
    file_name = result["file"].replace("\\", "/").rsplit("/", 1)[-1]
    assert upload["url"] == f"https://backup.example.co/storage/v1/object/backups/{file_name}"
    assert upload["headers"]["Authorization"] == "Bearer writer-jwt"   # her token, not a key
    assert upload["headers"]["x-upsert"] == "false"                     # never overwrite a backup
    assert json.loads(upload["content"])["tables"]["infra_checks"][0]["message"] == "שלום"
    assert result["offsite"] == f"supabase://backups/{file_name}"


def test_failed_upload_keeps_the_local_file_and_reports_the_error(configured, monkeypatch):
    monkeypatch.setattr(backup_offsite.httpx, "post", FakeBackupProject(upload_status=403).post)
    with pytest.raises(backup_offsite.OffsiteUploadFailed, match="HTTP 403"):
        backup_service.run_backup()
    assert len(list(configured.glob("backup_*.json"))) == 1   # the local backup is still there


def test_wrong_password_error_never_shows_the_password(configured, monkeypatch):
    monkeypatch.setattr(backup_offsite.httpx, "post", FakeBackupProject(sign_in_status=400).post)
    with pytest.raises(backup_offsite.OffsiteUploadFailed) as error:
        backup_service.run_backup()
    assert "test-only-password" not in str(error.value)


def test_unreachable_backup_project(configured, monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(backup_offsite.httpx, "post", down)
    with pytest.raises(backup_offsite.OffsiteUploadFailed, match="cannot reach"):
        backup_service.run_backup()


@pytest.mark.parametrize("missing", ["BACKUP_SUPABASE_URL", "BACKUP_SUPABASE_KEY",
                                     "BACKUP_WRITER_EMAIL", "BACKUP_WRITER_PASSWORD"])
def test_missing_setting_is_named_clearly(configured, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(backup_offsite.OffsiteNotConfigured, match=missing):
        backup_service.run_backup()


def test_placeholder_values_count_as_missing(configured, monkeypatch):
    monkeypatch.setenv("BACKUP_WRITER_PASSWORD", "your_backup_writer_password_here")
    with pytest.raises(backup_offsite.OffsiteNotConfigured, match="BACKUP_WRITER_PASSWORD"):
        backup_service.run_backup()


def test_cli_prints_offsite_copy(configured, monkeypatch, capsys):
    monkeypatch.setattr(backup_offsite.httpx, "post", FakeBackupProject().post)
    assert backup_cli.main() == 0
    assert "off-site copy: supabase://backups/backup_" in capsys.readouterr().out


def test_cli_says_local_file_was_saved_when_upload_fails(configured, monkeypatch, capsys):
    monkeypatch.setattr(backup_offsite.httpx, "post", FakeBackupProject(upload_status=500).post)
    assert backup_cli.main() == 1
    assert "local backup file was saved" in capsys.readouterr().out


def test_sign_in_answer_that_is_not_json_is_a_clear_error(configured, monkeypatch):
    def html_page(url, **kwargs):
        return httpx.Response(200, text="<html>proxy error</html>")
    monkeypatch.setattr(backup_offsite.httpx, "post", html_page)
    with pytest.raises(backup_offsite.OffsiteUploadFailed, match="unexpected answer"):
        backup_service.run_backup()


def test_rows_with_uuid_and_datetime_can_be_saved():
    """Rows read straight from Postgres (admin_store / psycopg) have uuid and datetime objects."""
    import uuid
    from datetime import datetime, timezone
    from app.data import backup_storage
    user_id = uuid.UUID("11111111-2222-3333-4444-555555555555")
    snapshot = {"created_at": "2026-12-23T01:00:00+00:00",
                "tables": {"profiles": [{"id": user_id, "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}]}}
    saved = json.loads(backup_storage.to_bytes(snapshot))
    row = saved["tables"]["profiles"][0]
    assert row["id"] == "11111111-2222-3333-4444-555555555555"
    assert row["created_at"].startswith("2026-12-01 00:00:00")


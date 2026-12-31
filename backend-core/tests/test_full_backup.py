from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo
from zipfile import ZipFile
import hashlib
import json
import httpx
import pytest
from app.data import full_backup
from app.full_backup_scheduler import seconds_until_backup


@pytest.fixture
def configured(monkeypatch):
    source_ref = 's' * 20
    host = f'db.{source_ref}.supabase.co'
    monkeypatch.delenv('BACKUP_DESTINATION', raising=False)
    monkeypatch.setenv('BACKUP_DATABASE_URL', f'postgresql://backup:synthetic@{host}/postgres?sslmode=disable')
    monkeypatch.setenv('BACKUP_EXPECTED_HOST', host)
    monkeypatch.setenv('BACKUP_SOURCE_PROJECT_REF', source_ref)
    monkeypatch.setenv('BACKUP_SUPABASE_URL', f'https://{"d" * 20}.supabase.co')
    monkeypatch.setenv('BACKUP_SUPABASE_KEY', 'sb_publishable_synthetic')
    monkeypatch.setenv('BACKUP_BUCKET', 'synthetic-test-backups')
    monkeypatch.delenv('BACKUP_STORAGE_FILES_INCLUDED', raising=False)
    monkeypatch.delenv('BACKUP_STORAGE_EXPORT_DIR', raising=False)
    monkeypatch.setattr(full_backup, 'writer_credentials', lambda: {
        'email': 'writer@example.invalid', 'password': 'synthetic',
    })


def test_archive_upload_includes_integrity_and_never_claims_storage_objects(configured):
    calls, paths = [], []

    def fake_auth_and_storage(request):
        calls.append(request)
        if request.url.path == '/auth/v1/token':
            return httpx.Response(200, json={'access_token': 'synthetic-writer'})
        return httpx.Response(200, json={})

    def dump(path):
        paths.append(path)
        path.write_bytes(b'PGDMP synthetic archive')

    result = full_backup.run_full_backup(dump, transport=httpx.MockTransport(fake_auth_and_storage))
    _, archive_request, manifest_request = calls
    assert result['sha256'] == hashlib.sha256(archive_request.read()).hexdigest()
    assert archive_request.headers['authorization'] == 'Bearer synthetic-writer'
    assert archive_request.headers['x-upsert'] == 'false'
    assert archive_request.url.path.endswith('/synthetic-test-backups/' + result['key'])
    assert manifest_request.url.path == archive_request.url.path + '.manifest.json'
    assert json.loads(manifest_request.read()) == result
    assert 'database-only' in result['coverage']
    assert not paths[0].exists()


@pytest.mark.parametrize('stage', ['sign-in', 'dump', 'upload', 'manifest'])
def test_failure_never_reports_success_or_falls_back_locally(configured, stage):
    calls = []

    def fake_auth_and_storage(request):
        calls.append(request)
        if request.url.path == '/auth/v1/token':
            if stage == 'sign-in':
                return httpx.Response(400, text='private hint')
            return httpx.Response(200, json={'access_token': 'synthetic-writer'})
        if stage == 'upload' or (stage == 'manifest' and request.url.path.endswith('.manifest.json')):
            return httpx.Response(500, text='private hint')
        return httpx.Response(200, json={})

    def dump(path):
        if stage == 'dump':
            raise full_backup.BackupUnavailable()
        path.write_bytes(b'synthetic')

    with pytest.raises(full_backup.BackupUnavailable) as exc:
        full_backup.run_full_backup(dump, transport=httpx.MockTransport(fake_auth_and_storage))
    assert 'private hint' not in str(exc.value)
    assert len(calls) == ({'sign-in': 1, 'dump': 1, 'upload': 2, 'manifest': 3}[stage])


@pytest.mark.parametrize(('variable', 'value'), [
    ('BACKUP_SUPABASE_URL', ''),
    ('BACKUP_SUPABASE_URL', 'http://dddddddddddddddddddd.supabase.co'),
    ('BACKUP_SUPABASE_URL', 'https://ssssssssssssssssssss.supabase.co'),
    ('BACKUP_SUPABASE_KEY', 'sb_secret_invalid'),
    ('BACKUP_BUCKET', '../invalid'),
])
def test_unsafe_destination_fails_before_dump_or_auth(configured, monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    dump, request = Mock(), Mock()
    with pytest.raises(full_backup.BackupUnavailable):
        full_backup.run_full_backup(dump, transport=httpx.MockTransport(request))
    dump.assert_not_called()
    request.assert_not_called()


def test_archive_names_differ_between_runs(configured):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'access_token': 'synthetic'}))
    first = full_backup.run_full_backup(lambda path: path.write_bytes(b'first'), transport=transport)
    second = full_backup.run_full_backup(lambda path: path.write_bytes(b'second'), transport=transport)
    assert first['key'] != second['key']


def test_dump_enforces_source_and_tls_without_secret_in_argv(configured,tmp_path):
    path=tmp_path/'archive.dump'
    def run(argv,**kwargs):
        assert 'synthetic' not in ' '.join(argv)
        assert kwargs['env']['PGDATABASE'] == 'postgres'
        assert kwargs['env']['PGSSLMODE'] == 'require'
        assert kwargs['env']['PGCONNECT_TIMEOUT'] == '10'
        assert kwargs['env']['PGPASSWORD'] == 'synthetic'
        assert '--schema=auth' in argv
        assert '--schema=app_private' in argv
        path.write_bytes(b'PGDMP')
        return SimpleNamespace(returncode=0)
    full_backup.dump_database(path,runner=run)
    assert path.stat().st_mode & 0o777 == 0o600


def test_wrong_source_host_stops_before_dump(configured,monkeypatch,tmp_path):
    monkeypatch.setenv('BACKUP_EXPECTED_HOST','different.example.invalid')
    runner=Mock()
    with pytest.raises(full_backup.BackupUnavailable): full_backup.dump_database(tmp_path/'dump',runner)
    runner.assert_not_called()


def test_stderr_is_not_leaked(configured,tmp_path):
    with pytest.raises(full_backup.BackupUnavailable) as exc:
        full_backup.dump_database(tmp_path/'dump',lambda *a,**kw:SimpleNamespace(returncode=1,stderr=b'secret'))
    assert 'secret' not in str(exc.value)


def test_cannot_claim_storage_backup_using_a_flag(configured,monkeypatch):
    monkeypatch.setenv('BACKUP_STORAGE_FILES_INCLUDED','true')
    with pytest.raises(full_backup.BackupUnavailable): full_backup.run_full_backup()


@pytest.fixture
def exported_storage(configured, monkeypatch, tmp_path):
    export = tmp_path / "qa-storage"
    folder = export / "course-materials" / "fixtures"
    folder.mkdir(parents=True)
    (folder / "synthetic.csv").write_bytes(b"fixture,name\n1,Synthetic\n")
    monkeypatch.setenv("BACKUP_STORAGE_EXPORT_DIR", str(export))
    return export


def test_storage_export_preserves_paths_and_is_committed_by_manifest(exported_storage):
    uploaded = {}

    def provider(request):
        if request.url.path == "/auth/v1/token":
            return httpx.Response(200, json={"access_token": "synthetic-writer"})
        assert request.headers["x-upsert"] == "false"
        uploaded[request.url.path] = request.read()
        return httpx.Response(200, json={})

    manifest = full_backup.run_full_backup(
        lambda path: path.write_bytes(b"PGDMP fixture"), transport=httpx.MockTransport(provider),
    )
    archive_path, storage_path, manifest_path = uploaded
    storage = manifest["storage_export"]
    assert storage_path.endswith(storage["key"])
    assert manifest_path == archive_path + ".manifest.json"
    assert json.loads(uploaded[manifest_path]) == manifest
    assert storage["sha256"] == hashlib.sha256(uploaded[storage_path]).hexdigest()
    assert storage["bytes"] == len(uploaded[storage_path])
    assert storage["files"] == 1
    with ZipFile(BytesIO(uploaded[storage_path])) as archive:
        filename = "course-materials/fixtures/synthetic.csv"
        assert archive.namelist() == [filename]
        assert archive.read(filename) == (exported_storage / filename).read_bytes()


def test_storage_upload_error_does_not_publish_completion_manifest(exported_storage):
    requests = []

    def provider(request):
        requests.append(request.url.path)
        if request.url.path == "/auth/v1/token":
            return httpx.Response(200, json={"access_token": "synthetic-writer"})
        if request.url.path.endswith("/storage.zip"):
            return httpx.Response(500, text="private provider detail")
        return httpx.Response(200, json={})

    with pytest.raises(full_backup.BackupUnavailable, match="Remote backup upload failed"):
        full_backup.run_full_backup(
            lambda path: path.write_bytes(b"PGDMP fixture"), transport=httpx.MockTransport(provider),
        )
    assert len(requests) == 3
    assert requests[-2].endswith("/database.dump") and requests[-1].endswith("/storage.zip")


def test_export_rejects_links_before_uploading_any_object(exported_storage):
    (exported_storage / "outside").symlink_to(exported_storage.parent)
    provider = Mock(return_value=httpx.Response(200, json={"access_token": "synthetic"}))
    with pytest.raises(full_backup.BackupUnavailable, match="symbolic links"):
        full_backup.run_full_backup(
            lambda path: path.write_bytes(b"PGDMP fixture"), transport=httpx.MockTransport(provider),
        )
    assert provider.call_count == 1
    assert provider.call_args.args[0].url.path == "/auth/v1/token"


def test_scheduler_targets_3am_in_israel_in_both_seasons():
    for month in (1,7):
        now=datetime(2026,month,2,2,30,tzinfo=ZoneInfo('Asia/Jerusalem'))
        assert seconds_until_backup(now)==1800
        now=now.replace(hour=3,minute=0)
        assert seconds_until_backup(now)==24*3600

import httpx
import pytest

from app.data import storage_backup as sb
from app.data.full_backup import BackupUnavailable


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setenv(
        'BACKUP_SOURCE_PROJECT_REF',
        'nujyonwfnxmrfuuftuac'
    )
    monkeypatch.setenv(
        'BACKUP_SOURCE_SUPABASE_KEY',
        'sb_publishable_test'
    )
    monkeypatch.setattr(
        sb, 'reader_credentials',
        lambda: {
            'email': 'reader@example.test',
            'password': 'synthetic'
        }
    )


def mock_api(role='backup_reader', status=200, content=b'hello'):
    def handler(request):
        if request.url.path == '/auth/v1/token':
            return httpx.Response(
                200,
                json={
                    'access_token': 'synthetic-token',
                    'user': {
                        'app_metadata': {
                            'machine_role': role
                        }
                    }
                }
            )

        assert request.method == 'GET'
        assert request.headers['Authorization'] == (
            'Bearer synthetic-token'
        )
        assert request.url.path.startswith(
            '/storage/v1/object/authenticated/'
        )

        return httpx.Response(status, content=content)

    return httpx.MockTransport(handler)


def test_download_success(config, tmp_path):
    target = tmp_path / 'export'

    count = sb.download_storage_export(
        target,
        transport=mock_api(),
        inventory=lambda: [
            ('course-materials', 'course1/file.txt', '5'),
            ('submissions', 'course1/task/file.txt', '5'),
        ],
    )

    assert count == 2
    assert (
        target / 'course-materials/course1/file.txt'
    ).read_bytes() == b'hello'
    assert (
        target / 'submissions/course1/task/file.txt'
    ).read_bytes() == b'hello'


def test_wrong_role(config, tmp_path):
    with pytest.raises(BackupUnavailable):
        sb.download_storage_export(
            tmp_path / 'export',
            transport=mock_api(role='student'),
            inventory=lambda: [],
        )


def test_download_failure(config, tmp_path):
    with pytest.raises(BackupUnavailable):
        sb.download_storage_export(
            tmp_path / 'export',
            transport=mock_api(status=403),
            inventory=lambda: [
                ('submissions', 'file.txt', '5')
            ],
        )


def test_size_mismatch(config, tmp_path):
    with pytest.raises(BackupUnavailable):
        sb.download_storage_export(
            tmp_path / 'export',
            transport=mock_api(),
            inventory=lambda: [
                ('submissions', 'file.txt', '999')
            ],
        )


@pytest.mark.parametrize('name', [
    '../outside.txt',
    '/absolute.txt',
    'folder/../../outside.txt',
    'folder\\outside.txt',
    'folder//file.txt',
])
def test_unsafe_path(tmp_path, name):
    with pytest.raises(BackupUnavailable):
        sb.safe_object_path(
            tmp_path, 'submissions', name
        )


def test_unapproved_bucket(tmp_path):
    with pytest.raises(BackupUnavailable):
        sb.safe_object_path(
            tmp_path, 'private-other', 'file.txt'
        )


def test_empty_inventory(config, tmp_path):
    count = sb.download_storage_export(
        tmp_path / 'export',
        transport=mock_api(),
        inventory=lambda: [],
    )

    assert count == 0


def test_automatic_storage_full_backup(monkeypatch):
    import hashlib
    import json
    from contextlib import contextmanager
    from io import BytesIO
    from zipfile import ZipFile

    from app.data import full_backup as fb

    monkeypatch.setenv(
        'BACKUP_STORAGE_AUTO_EXPORT', 'true'
    )
    monkeypatch.delenv(
        'BACKUP_STORAGE_EXPORT_DIR', raising=False
    )

    uploaded = {}

    def fake_dump(path):
        path.write_bytes(b'synthetic database')

    def fake_export(destination):
        destination.mkdir()
        folder = destination / 'course-materials'
        folder.mkdir()
        (folder / 'test.txt').write_bytes(b'hello')
        return 1

    @contextmanager
    def fake_uploader(transport):
        def upload(name, stream, content_type, length, digest):
            data = stream.read()
            assert len(data) == length
            assert hashlib.sha256(data).hexdigest() == digest
            uploaded[name] = data

        yield upload

    monkeypatch.setattr(
        sb, 'download_storage_export', fake_export
    )
    monkeypatch.setattr(
        fb, 'backup_uploader', fake_uploader
    )

    manifest = fb.run_full_backup(dump=fake_dump)

    assert len(uploaded) == 3
    assert manifest['storage_export']['files'] == 1

    archive = uploaded[manifest['storage_export']['key']]

    with ZipFile(BytesIO(archive)) as zipped:
        assert zipped.testzip() is None
        assert zipped.read(
            'course-materials/test.txt'
        ) == b'hello'

    saved_manifest = json.loads(
        uploaded[manifest['key'] + '.manifest.json']
    )

    assert saved_manifest == manifest

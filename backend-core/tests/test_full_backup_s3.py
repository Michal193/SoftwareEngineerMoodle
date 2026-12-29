from base64 import b64decode
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("boto3", reason="Install requirements-backup.txt to test the S3 worker")

from botocore.exceptions import ClientError

from app.data import full_backup


@pytest.fixture
def configured_s3(monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_DESTINATION", "s3")
    monkeypatch.setenv("BACKUP_BUCKET", "moodle-qa-backups")
    monkeypatch.setenv("BACKUP_S3_REGION", "us-east-1")
    monkeypatch.setenv("BACKUP_S3_EXPECTED_BUCKET_OWNER", "123456789012")
    monkeypatch.delenv("BACKUP_STORAGE_FILES_INCLUDED", raising=False)
    monkeypatch.delenv("BACKUP_STORAGE_EXPORT_DIR", raising=False)
    secret = tmp_path / "backup_writer_credentials"
    secret.write_text(dumps({
        "access_key_id": "synthetic-access", "secret_access_key": "synthetic-secret",
        "session_token": "synthetic-session",
    }))
    monkeypatch.setattr(full_backup, "WRITER_SECRET", secret)
    client_factory = Mock()
    monkeypatch.setattr(full_backup, "s3_client", client_factory)
    return client_factory


def test_s3_uploads_archive_then_manifest_with_same_protections(configured_s3):
    client = configured_s3.return_value
    uploads = []

    def put(**params):
        uploads.append({**params, "Body": params["Body"].read()})

    client.put_object.side_effect = put
    archive = b"PGDMP synthetic archive"
    manifest = full_backup.run_full_backup(lambda path: path.write_bytes(archive))

    configured_s3.assert_called_once_with("us-east-1", "synthetic-access", "synthetic-secret", "synthetic-session")
    client.close.assert_called_once()
    assert [obj["Key"] for obj in uploads] == [manifest["key"], manifest["key"] + ".manifest.json"]
    assert uploads[0]["Body"] == archive
    assert loads(uploads[1]["Body"]) == manifest
    assert manifest["sha256"] == sha256(archive).hexdigest()
    assert "database-only" in manifest["coverage"]
    for obj in uploads:
        assert obj["Bucket"] == "moodle-qa-backups"
        assert obj["ExpectedBucketOwner"] == "123456789012"
        assert obj["IfNoneMatch"] == "*"
        assert obj["ServerSideEncryption"] == "AES256"
        assert obj["ContentLength"] == len(obj["Body"])
        assert b64decode(obj["ChecksumSHA256"]) == sha256(obj["Body"]).digest()


@pytest.mark.parametrize("failure_at,code", [(1, "PreconditionFailed"), (1, "ConditionalRequestConflict"),
                                             (2, "AccessDenied")])
def test_s3_rejects_conflicts_and_incomplete_uploads(configured_s3, failure_at, code):
    client = configured_s3.return_value
    error = ClientError({"Error": {"Code": code, "Message": "private provider detail"}}, "PutObject")
    client.put_object.side_effect = [{}] * (failure_at - 1) + [error]
    with pytest.raises(full_backup.BackupUnavailable, match="AWS S3 backup upload failed") as failure:
        full_backup.run_full_backup(lambda path: path.write_bytes(b"synthetic backup"))
    assert "private provider detail" not in str(failure.value)
    assert client.put_object.call_count == failure_at
    client.close.assert_called_once()


@pytest.mark.parametrize("setting,value", [
    ("BACKUP_DESTINATION", "unexpected"),
    ("BACKUP_BUCKET", ""),
    ("BACKUP_BUCKET", "../bucket"),
    ("BACKUP_S3_REGION", ""),
    ("BACKUP_S3_EXPECTED_BUCKET_OWNER", ""),
    ("BACKUP_STORAGE_FILES_INCLUDED", "true"),
])
def test_invalid_s3_configuration_fails_before_dump(configured_s3, monkeypatch, setting, value):
    monkeypatch.setenv(setting, value)
    dump = Mock()
    with pytest.raises(full_backup.BackupUnavailable):
        full_backup.run_full_backup(dump)
    configured_s3.assert_not_called()
    dump.assert_not_called()


def test_s3_writer_secret_cannot_fall_back_to_ambient_aws_credentials(configured_s3):
    full_backup.WRITER_SECRET.unlink()
    dump = Mock()
    with pytest.raises(full_backup.BackupUnavailable, match="backup-writer credentials"):
        full_backup.run_full_backup(dump)
    configured_s3.assert_not_called()
    dump.assert_not_called()


def test_s3_client_ignores_aws_endpoint_overrides(monkeypatch):
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://other-storage.example.invalid")
    monkeypatch.setenv("AWS_IGNORE_CONFIGURED_ENDPOINT_URLS", "false")
    client = full_backup.s3_client("us-west-2", "synthetic-access", "synthetic-secret", None)
    try:
        assert client.meta.endpoint_url == "https://s3.us-west-2.amazonaws.com"
        assert client.meta.config.signature_version == "s3v4"
    finally:
        client.close()


def test_s3_policy_requires_create_only_writes_at_bucket_and_principal():
    templates = Path(__file__).resolve().parents[2] / "infra" / "backup"
    bucket = loads((templates / "s3-bucket-policy.json").read_text())["Statement"]
    writer = loads((templates / "s3-writer-policy.json").read_text())["Statement"]

    assert len(bucket) == len(writer) == 1
    assert bucket[0]["Principal"] == "*"
    assert bucket[0]["Effect"] == "Deny"
    assert bucket[0]["Condition"] == {"StringNotEquals": {"s3:if-none-match": "*"}}
    assert writer[0]["Effect"] == "Allow"
    assert writer[0]["Condition"] == {"StringEquals": {"s3:if-none-match": "*"}}
    assert bucket[0]["Action"] == writer[0]["Action"] == "s3:PutObject"
    assert bucket[0]["Resource"] == writer[0]["Resource"] == "arn:aws:s3:::REPLACE_WITH_PRIVATE_BUCKET/moodle/*"

"""Server-only pg_dump and private object storage delivery (#264)."""
import base64
import hashlib
import json
import os
import re
import stat
import subprocess
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from functools import partial
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import httpx


class BackupUnavailable(Exception):
    pass


WRITER_SECRET = Path('/run/secrets/backup_writer_credentials')


def backup_database_url():
    secret = Path('/run/secrets/backup_database_url')
    dsn = secret.read_text().strip() if secret.exists() else os.getenv('BACKUP_DATABASE_URL', '')
    expected = os.getenv('BACKUP_EXPECTED_HOST', '')
    if not dsn or not expected:
        raise BackupUnavailable('Backup source is not configured')
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    try:
        config = conninfo_to_dict(dsn)
        source_ref = os.getenv('BACKUP_SOURCE_PROJECT_REF', '')
        host = config.get('host', '')
        direct = host == f'db.{source_ref}.supabase.co'
        pooler = host.endswith('.pooler.supabase.com') and config.get('user', '').endswith(f'.{source_ref}')
        if host != expected or not config.get('dbname') or not (direct or pooler):
            raise ValueError()
        # Ignore any weaker TLS option supplied in the source DSN.
        return make_conninfo(dsn, sslmode='require', connect_timeout=10)
    except Exception:
        raise BackupUnavailable('Backup source does not match expected host') from None


def dump_database(path, runner=subprocess.run):
    from psycopg.conninfo import conninfo_to_dict

    config = conninfo_to_dict(backup_database_url())
    env = os.environ.copy()

    for field, variable in {
        'host': 'PGHOST',
        'port': 'PGPORT',
        'user': 'PGUSER',
        'password': 'PGPASSWORD',
        'dbname': 'PGDATABASE',
        'sslmode': 'PGSSLMODE',
        'connect_timeout': 'PGCONNECT_TIMEOUT',
    }.items():
        env.pop(variable, None)
        if field in config:
            env[variable] = config[field]
    try:
        result = runner(['pg_dump', '--format=custom', '--no-owner', '--no-privileges',
                         '--schema=public', '--schema=auth', '--schema=app_private', '--schema=storage',
                         '--file', str(path)], env=env, capture_output=True, timeout=3600, check=False)
        if result.returncode != 0 or not path.is_file() or path.stat().st_size == 0:
            raise BackupUnavailable('Database dump failed')
        path.chmod(0o600)
    except (OSError, subprocess.TimeoutExpired):
        raise BackupUnavailable('Database dump failed') from None


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def storage_export_path():
    configured = os.getenv('BACKUP_STORAGE_EXPORT_DIR')
    if not configured:
        if os.getenv('BACKUP_STORAGE_FILES_INCLUDED') == 'true':
            raise BackupUnavailable('A Storage export directory must be configured')
        return None
    source = Path(configured)
    if source.is_symlink() or not source.is_dir():
        raise BackupUnavailable('Storage export must be a readable directory')
    return source


def archive_storage_export(source, destination):
    """Archive the supplied export, preserving its bucket-relative paths."""
    def fail_on_walk_error(error):
        raise error

    count = 0
    try:
        with ZipFile(destination, 'w', compression=ZIP_DEFLATED, strict_timestamps=False) as archive:
            for directory, folders, files in os.walk(source, onerror=fail_on_walk_error):
                folders.sort()
                root = Path(directory)
                if any((root / name).is_symlink() for name in folders):
                    raise BackupUnavailable('Storage export cannot contain symbolic links')
                for name in sorted(files):
                    entry = root / name
                    if not stat.S_ISREG(entry.lstat().st_mode):
                        raise BackupUnavailable('Storage export can contain only regular files')
                    archive.write(entry, entry.relative_to(source).as_posix())
                    count += 1
    except OSError:
        raise BackupUnavailable('Storage export could not be archived') from None
    return count


def destination_config():
    url = os.getenv('BACKUP_SUPABASE_URL', '').rstrip('/')
    key = os.getenv('BACKUP_SUPABASE_KEY', '')
    bucket = os.getenv('BACKUP_BUCKET') or 'backups'
    source_ref = os.getenv('BACKUP_SOURCE_PROJECT_REF', '')
    destination = re.fullmatch(r'https://([a-z0-9]{20})\.supabase\.co', url)
    if not destination:
        raise BackupUnavailable('Configure the HTTPS URL of the backup Supabase project')
    if not re.fullmatch(r'[a-z0-9]{20}', source_ref) or destination[1] == source_ref:
        raise BackupUnavailable('The source and backup must be separate Supabase projects')
    if not key.startswith('sb_publishable_'):
        raise BackupUnavailable('Configure the backup project publishable key')
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}', bucket):
        raise BackupUnavailable('Configure the private backup bucket')
    return url, key, bucket


def writer_credentials():
    try:
        credentials = json.loads(WRITER_SECRET.read_text())
        email, password = credentials['email'], credentials['password']
        if not isinstance(email, str) or not isinstance(password, str) or not email or not password:
            raise ValueError()
        return {'email': email, 'password': password}
    except (OSError, ValueError, TypeError, KeyError):
        raise BackupUnavailable('Configure the backup-writer credentials') from None


def writer_session(client, url, key):
    try:
        response = client.post(
            f'{url}/auth/v1/token', params={'grant_type': 'password'},
            headers={'apikey': key}, json=writer_credentials(),
        )
        response.raise_for_status()
        token = response.json()['access_token']
        if not isinstance(token, str) or not token:
            raise ValueError()
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        raise BackupUnavailable('Backup-writer sign-in failed') from None
    return {'apikey': key, 'Authorization': f'Bearer {token}', 'x-upsert': 'false'}


def upload(client, url, headers, content, content_type, length):
    try:
        response = client.post(
            url, content=content,
            headers={**headers, 'Content-Type': content_type, 'Content-Length': str(length)},
        )
        response.raise_for_status()
    except httpx.HTTPError:
        raise BackupUnavailable('Remote backup upload failed') from None


def s3_destination_config():
    bucket = os.getenv('BACKUP_BUCKET', '')
    region = os.getenv('BACKUP_S3_REGION', '')
    owner = os.getenv('BACKUP_S3_EXPECTED_BUCKET_OWNER', '')
    if (not re.fullmatch(r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', bucket)
            or not re.fullmatch(r'[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+', region)
            or not re.fullmatch(r'[0-9]{12}', owner)):
        raise BackupUnavailable('Configure the private AWS S3 bucket, region and account ID')
    try:
        secret = json.loads(WRITER_SECRET.read_text())
        access_key = secret['access_key_id']
        secret_key = secret['secret_access_key']
        session_token = secret.get('session_token')
        if (not all(isinstance(value, str) and value.strip() for value in (access_key, secret_key))
                or (session_token is not None and
                    (not isinstance(session_token, str) or not session_token.strip()))):
            raise ValueError()
    except (OSError, ValueError, TypeError, KeyError):
        raise BackupUnavailable('Configure the AWS S3 backup-writer credentials') from None
    return bucket, region, owner, access_key, secret_key, session_token


def s3_client(region, access_key, secret_key, session_token):
    import boto3
    from botocore.config import Config

    return boto3.client(
        's3', region_name=region, use_ssl=True,
        aws_access_key_id=access_key, aws_secret_access_key=secret_key,
        aws_session_token=session_token,
        config=Config(
            signature_version='s3v4', ignore_configured_endpoint_urls=True,
            connect_timeout=10, read_timeout=300, retries={'mode': 'standard', 'total_max_attempts': 3},
        ),
    )


def upload_s3(client, bucket, owner, key, stream, content_type, length, digest):
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        client.put_object(
            Bucket=bucket, Key=key, Body=stream, ContentType=content_type, ContentLength=length,
            ExpectedBucketOwner=owner, IfNoneMatch='*', ServerSideEncryption='AES256',
            ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode('ascii'),
        )
    except (BotoCoreError, ClientError):
        raise BackupUnavailable('AWS S3 backup upload failed') from None


@contextmanager
def backup_uploader(transport):
    destination = os.getenv('BACKUP_DESTINATION', 'supabase')
    if destination == 's3':
        bucket, region, owner, access_key, secret_key, session_token = s3_destination_config()
        with closing(s3_client(region, access_key, secret_key, session_token)) as client:
            yield partial(upload_s3, client, bucket, owner)
        return
    if destination != 'supabase':
        raise BackupUnavailable('Configure a supported backup destination')

    url, key, bucket = destination_config()
    target = f'{url}/storage/v1/object/{bucket}'
    with httpx.Client(timeout=httpx.Timeout(300, connect=10), transport=transport) as client:
        headers = writer_session(client, url, key)

        def upload_object(object_name, stream, content_type, length, _digest):
            blocks = iter(lambda: stream.read(1024 * 1024), b'')
            upload(client, f'{target}/{object_name}', headers, blocks, content_type, length)

        yield upload_object


def run_full_backup(dump=dump_database, *, transport=None):
    automatic_storage = (
        os.getenv('BACKUP_STORAGE_AUTO_EXPORT') == 'true'
    )

    storage_export = (
        None if automatic_storage else storage_export_path()
    )

    if automatic_storage and os.getenv('BACKUP_STORAGE_EXPORT_DIR'):
        raise BackupUnavailable('Conflicting Storage export settings')

    created_at = datetime.now(timezone.utc)
    stamp = created_at.strftime('%Y-%m-%dT%H-%M-%S.%fZ')
    prefix = f'moodle/{stamp}-{uuid4().hex}'
    object_name = prefix + '/database.dump'
    with backup_uploader(transport) as upload_object:
        with TemporaryDirectory(prefix='moodle-backup-') as folder:
            path = Path(folder) / 'database.dump'
            dump(path)
            size = path.stat().st_size
            manifest = {
                'created_at': created_at.isoformat(),
                'key': object_name,
                'sha256': sha256_file(path),
                'bytes': size,
                'coverage': 'database-only; storage objects require a separate backup',
                'schemas': ['public', 'auth', 'app_private', 'storage'],
            }
            storage_archive = Path(folder) / 'storage.zip'

            if automatic_storage:
                from app.data.storage_backup import download_storage_export

                storage_export = Path(folder) / 'storage-export'
                expected_files = download_storage_export(storage_export)

            if storage_export is not None:
                files = archive_storage_export(storage_export, storage_archive)

                if automatic_storage and files != expected_files:
                    raise BackupUnavailable('Storage file count mismatch')

                manifest['storage_export'] = {
                    'key': prefix + '/storage.zip',
                    'sha256': sha256_file(storage_archive),
                    'bytes': storage_archive.stat().st_size,
                    'files': files,
                }
                manifest['coverage'] = 'database and supplied Storage export'
            with path.open('rb') as stream:
                upload_object(object_name, stream, 'application/octet-stream', size, manifest['sha256'])
            if storage := manifest.get('storage_export'):
                with storage_archive.open('rb') as stream:
                    upload_object(storage['key'], stream, 'application/zip', storage['bytes'], storage['sha256'])
            payload = json.dumps(manifest).encode()
            upload_object(
                object_name + '.manifest.json', BytesIO(payload), 'application/json',
                len(payload), hashlib.sha256(payload).hexdigest(),
            )
    return manifest

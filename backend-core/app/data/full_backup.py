"""Server-only pg_dump and private Supabase Storage delivery (#264); no HTTP endpoint."""
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx


class BackupUnavailable(Exception):
    pass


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
    env = os.environ.copy()
    env['PGDATABASE'] = backup_database_url()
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


def destination_config():
    url = os.getenv('BACKUP_SUPABASE_URL', '').rstrip('/')
    key = os.getenv('BACKUP_SUPABASE_KEY', '')
    bucket = os.getenv('BACKUP_BUCKET', 'backups')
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
    if os.getenv('BACKUP_STORAGE_FILES_INCLUDED') == 'true':
        raise BackupUnavailable('Storage object backup is not implemented by this command')
    return url, key, bucket


def writer_credentials():
    try:
        credentials = json.loads(Path('/run/secrets/backup_writer_credentials').read_text())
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


def run_full_backup(dump=dump_database, *, transport=None):
    url, key, bucket = destination_config()
    created_at = datetime.now(timezone.utc)
    stamp = created_at.strftime('%Y-%m-%dT%H-%M-%S.%fZ')
    object_name = f'moodle/{stamp}-{uuid4().hex}/database.dump'
    target = f'{url}/storage/v1/object/{bucket}/{object_name}'
    with httpx.Client(timeout=httpx.Timeout(300, connect=10), transport=transport) as client:
        headers = writer_session(client, url, key)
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
            with path.open('rb') as stream:
                blocks = iter(lambda: stream.read(1024 * 1024), b'')
                upload(client, target, headers, blocks, 'application/octet-stream', size)
            payload = json.dumps(manifest).encode()
            upload(client, target + '.manifest.json', headers, payload, 'application/json', len(payload))
    return manifest

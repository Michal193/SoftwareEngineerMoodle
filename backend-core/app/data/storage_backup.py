import json
import os
import re
from pathlib import Path

import httpx

from app.data.full_backup import BackupUnavailable


READER_SECRET = Path('/run/secrets/backup_reader_credentials')
SOURCE_BUCKETS = ('course-materials', 'submissions')


def source_config():
    source_ref = os.getenv('BACKUP_SOURCE_PROJECT_REF', '')
    key = os.getenv('BACKUP_SOURCE_SUPABASE_KEY', '')

    if not re.fullmatch(r'[a-z0-9]{20}', source_ref):
        raise BackupUnavailable('Invalid Storage source project')

    if not key.startswith('sb_publishable_'):
        raise BackupUnavailable('Configure source publishable key')

    return f'https://{source_ref}.supabase.co', key


def reader_credentials():
    try:
        credentials = json.loads(READER_SECRET.read_text())
        email = credentials['email']
        password = credentials['password']

        if not all(
            isinstance(v, str) and v.strip()
            for v in (email, password)
        ):
            raise ValueError()

        return {'email': email, 'password': password}

    except (OSError, ValueError, TypeError, KeyError):
        raise BackupUnavailable(
            'Configure backup-reader credentials'
        ) from None


def reader_session(client, url, key):
    try:
        response = client.post(
            f'{url}/auth/v1/token',
            params={'grant_type': 'password'},
            headers={'apikey': key},
            json=reader_credentials(),
        )
        response.raise_for_status()

        data = response.json()
        token = data['access_token']
        metadata = data['user']['app_metadata']

        if metadata.get('machine_role') != 'backup_reader':
            raise ValueError()

        if not isinstance(token, str) or not token:
            raise ValueError()

    except (httpx.HTTPError, ValueError, TypeError,
            KeyError, AttributeError):
        raise BackupUnavailable(
            'Backup-reader sign-in failed'
        ) from None

    return {
        'apikey': key,
        'Authorization': f'Bearer {token}',
    }


def storage_inventory():
    import psycopg
    from app.data.full_backup import backup_database_url

    try:
        with psycopg.connect(backup_database_url()) as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT bucket_id, name, metadata->>'size'
                    FROM storage.objects
                    WHERE bucket_id IN (%s, %s)
                    ORDER BY bucket_id, name
                    """,
                    SOURCE_BUCKETS,
                )
                return cursor.fetchall()

    except psycopg.Error:
        raise BackupUnavailable(
            'Storage inventory query failed'
        ) from None


def safe_object_path(root, bucket, name):
    if bucket not in SOURCE_BUCKETS:
        raise BackupUnavailable('Unexpected Storage bucket')

    if not isinstance(name, str) or '\\' in name or '\x00' in name:
        raise BackupUnavailable('Unsafe Storage object path')

    parts = name.split('/')

    if any(part in ('', '.', '..') for part in parts):
        raise BackupUnavailable('Unsafe Storage object path')

    return root.joinpath(bucket, *parts)


def download_storage_export(
    destination, *, transport=None, inventory=storage_inventory
):
    from urllib.parse import quote

    url, key = source_config()
    objects = inventory()
    destination = Path(destination)

    try:
        destination.mkdir(mode=0o700, exist_ok=False)

        with httpx.Client(
            timeout=httpx.Timeout(300, connect=10),
            transport=transport,
            follow_redirects=False,
        ) as client:

            headers = reader_session(client, url, key)

            for bucket, name, expected_size in objects:
                target = safe_object_path(
                    destination, bucket, name
                )

                target.parent.mkdir(
                    parents=True, exist_ok=True
                )

                encoded_name = quote(name, safe='/')

                endpoint = (
                    f'{url}/storage/v1/object/authenticated/'
                    f'{bucket}/{encoded_name}'
                )

                size = 0

                with client.stream(
                    'GET', endpoint, headers=headers
                ) as response:

                    response.raise_for_status()

                    with target.open('xb') as output:
                        target.chmod(0o600)

                        for chunk in response.iter_bytes():
                            output.write(chunk)
                            size += len(chunk)

                if expected_size is not None:
                    if size != int(expected_size):
                        raise BackupUnavailable(
                            'Storage object size mismatch'
                        )

        return len(objects)

    except (httpx.HTTPError, OSError, ValueError, TypeError):
        raise BackupUnavailable(
            'Storage export failed'
        ) from None

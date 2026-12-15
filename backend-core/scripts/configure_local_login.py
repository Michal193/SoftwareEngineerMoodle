"""Install a login database secret in the running local Core container."""
from getpass import GetPassWarning, getpass
import subprocess
from urllib.parse import quote
import warnings


INSTALL_SECRET = """
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

import psycopg

dsn = sys.stdin.read()
try:
    with psycopg.connect(dsn, sslmode='require', connect_timeout=5) as connection:
        connection.execute('SELECT 1')
except psycopg.Error:
    sys.exit('DATABASE_CONNECTION_FAILED')

target = Path('/run/secrets/login_database_url')
target.parent.mkdir(parents=True, exist_ok=True)
with NamedTemporaryFile(mode='w', dir=target.parent, delete=False) as secret:
    pending = Path(secret.name)
    try:
        secret.write(dsn)
        secret.close()
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)
print('LOGIN_DATABASE_CONFIGURED')
"""


def main():
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            uri = getpass('1. Supabase Session pooler URI: ').strip()
            placeholder = next((p for p in ('[YOUR-PASSWORD]', '[YOUR-DATABASE-PASSWORD]') if p in uri), None)
            if not uri.startswith('postgresql://') or placeholder is None:
                print('URI_NOT_RECOGNIZED')
                return 1
            password = getpass('2. Database password: ')
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print('INPUT_CANCELLED_OR_TERMINAL_REQUIRED')
        return 1
    if not password:
        print('PASSWORD_MISSING')
        return 1

    dsn = uri.replace(placeholder, quote(password, safe=''), 1)
    return subprocess.run(
        ['docker', 'exec', '-i', 'moodle-backend-core', 'python', '-c', INSTALL_SECRET],
        input=dsn, text=True, check=False,
    ).returncode


if __name__ == '__main__':
    raise SystemExit(main())

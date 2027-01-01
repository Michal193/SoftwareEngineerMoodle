"""Trusted server database connection for atomic, persistent login attempts."""
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app.services.auth_service import AccountInactive, AuthenticationUnavailable, InvalidCredentials
from app.services.login_attempts import LoginState

LOGIN_DATABASE_SECRET = Path('/run/secrets/login_database_url')
LOCK_ATTEMPT = ('select failed_attempts, locked from public.login_attempts '
                'where user_id=%s for update')


_pool = None
_pool_lock = Lock()


def _login_pool(dsn):
    global _pool
    with _pool_lock:
        if _pool is None or _pool.conninfo != dsn:
            previous_pool = _pool
            _pool = ConnectionPool(
                dsn, min_size=4, max_size=16, timeout=5, open=True,
                kwargs={
                    'sslmode': 'require',
                    'connect_timeout': 5,
                    'row_factory': dict_row,
                    'options': '-c lock_timeout=7000 -c statement_timeout=10000',
                },
            )
            if previous_pool is not None:
                previous_pool.close()
        return _pool


def close_login_pool():
    global _pool
    with _pool_lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.close()


@contextmanager
def login_connection():
    try:
        try:
            dsn = LOGIN_DATABASE_SECRET.read_text().strip()
        except FileNotFoundError:
            dsn = os.getenv('LOGIN_DATABASE_URL', '')
        if not dsn:
            raise AuthenticationUnavailable()
        # The pool commits or rolls back before another login receives the connection.
        with _login_pool(dsn).connection() as connection:
            yield connection
    except (AccountInactive, InvalidCredentials, AuthenticationUnavailable):
        raise
    except Exception:
        raise AuthenticationUnavailable() from None


class PostgresLoginStore:
    def __init__(self, connection):
        self.connection = connection

    @contextmanager
    def transaction(self, account_id):
        # Caller owns the connection transaction, including commit on rejection.
        params = (account_id,)
        row = self.connection.execute(LOCK_ATTEMPT, params).fetchone()
        if row is None:
            self.connection.execute(
                'insert into public.login_attempts (user_id) values (%s) on conflict (user_id) do nothing',
                params)
            row = self.connection.execute(LOCK_ATTEMPT, params).fetchone()
            if row is None:
                raise AuthenticationUnavailable()
        initial_count, initial_locked = row['failed_attempts'], row['locked']
        state = LoginState(initial_count, initial_locked)
        yield state
        if (state.failed_attempts, state.locked) != (initial_count, initial_locked):
            self.connection.execute(
                'update public.login_attempts set failed_attempts=%s, locked=%s, updated_at=now() where user_id=%s',
                (state.failed_attempts, state.locked, account_id))

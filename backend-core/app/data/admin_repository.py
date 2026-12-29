"""Restricted SQL functions, reached only with verified provider identity."""
import os
from contextlib import contextmanager
from pathlib import Path
from app.services.admin_service import AdminForbidden, AdminUnavailable
from app.services.user_import import CsvFileError


@contextmanager
def admin_connection():
    try:
        secret = Path('/run/secrets/core_admin_database_url')
        dsn = secret.read_text().strip() if secret.exists() else os.getenv('CORE_ADMIN_DATABASE_URL', '')
        if not dsn:
            raise AdminUnavailable()
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(dsn, sslmode='require', connect_timeout=5, row_factory=dict_row,
                             options='-c statement_timeout=10000 -c lock_timeout=5000') as connection:
            yield connection
    except (AdminForbidden, CsvFileError):
        raise
    except Exception:
        raise AdminUnavailable() from None


class AdminRepository:
    @contextmanager
    def authorized(self, actor_id):
        with admin_connection() as connection:
            row = connection.execute('select app_private.core_is_admin(%s) as allowed', (actor_id,)).fetchone()
            if not row or row['allowed'] is not True:
                raise AdminForbidden()
            yield AdminSession(connection, actor_id)


class AdminSession:
    def __init__(self, connection, actor_id):
        self.connection, self.actor_id = connection, actor_id

    def conflict(self, national_id, email):
        row = self.connection.execute('select app_private.core_import_conflict(%s,%s,%s) as result',
                                      (self.actor_id, national_id, email)).fetchone()
        result = row['result']
        if result not in (None, 'national_id_exists', 'email_exists'):
            raise AdminUnavailable()
        return result

    def check_import_ready(self):
        row = self.connection.execute('select app_private.core_import_ready(%s) as ready',
                                      (self.actor_id,)).fetchone()
        if not row or row['ready'] is not True:
            raise AdminUnavailable()

    def verify_profile(self, user_id, row):
        result = self.connection.execute('select app_private.core_import_matches(%s,%s,%s,%s,%s) as valid',
            (self.actor_id, user_id, row['national_id'], row['email'], row['role'])).fetchone()
        return result and result['valid'] is True

    def existing_ids(self, ids):
        return [row['national_id'] for row in self.connection.execute(
            'select * from app_private.core_existing_ids(%s,%s)', (self.actor_id, ids)).fetchall()]

    def audit(self, before, limit):
        return self.connection.execute('select * from app_private.core_read_audit(%s,%s,%s)',
                                        (self.actor_id, before, limit)).fetchall()

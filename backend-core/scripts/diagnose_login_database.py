"""Read-only diagnosis. Print fixed labels only, never DSNs or exception text."""
import os
import sys


def connection_failure_category(error):
    # libpq connection failures often lack SQLSTATE. Inspect locally, emit constants only.
    message = str(error).lower()
    patterns = (
        ('PASSWORD_REJECTED', ('password authentication failed', 'wrong password')),
        ('POOLER_USER_OR_PROJECT_INVALID', ('tenant or user not found',)),
        ('DNS_FAILED', ('could not translate host name', 'name or service not known',
                        'temporary failure in name resolution', 'nodename nor servname')),
        ('CONNECTION_TIMEOUT', ('timeout expired', 'connection timed out')),
        ('CONNECTION_REFUSED', ('connection refused',)),
        ('NETWORK_UNREACHABLE', ('network is unreachable', 'no route to host')),
        ('TLS_FAILED', ('ssl error', 'certificate verify failed', 'ssl connection',
                        'server does not support ssl')),
        ('CONNECTION_STRING_INVALID', ('invalid connection option', 'invalid integer value',
                                       'invalid percent-encoded token', 'missing "="',
                                       'invalid uri', 'extra key/value separator')),
        ('POOLER_OPTIONS_REJECTED', ('unsupported startup parameter',)),
    )
    for category, fragments in patterns:
        if any(fragment in message for fragment in fragments):
            return category
    return 'CONNECTION_OR_DATABASE_FAILURE'


def main():
    dsn = os.getenv('LOGIN_DATABASE_URL', '')
    print('URL configured:', bool(dsn))
    placeholder = '[YOUR-PASSWORD]' in dsn
    print('Password placeholder remains:', placeholder)
    if not dsn or placeholder:
        return 1
    try:
        import psycopg
    except ImportError:
        print('Database check: DRIVER_MISSING')
        return 1
    try:
        with psycopg.connect(dsn, sslmode='require', connect_timeout=5,
                             options='-c statement_timeout=10000') as connection:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION READ ONLY')
                # Check access without retrieving any account rows.
                cursor.execute('SELECT id, email, role, status FROM public.profiles LIMIT 0')
                cursor.execute('SELECT user_id, failed_attempts, locked, updated_at '
                               'FROM public.login_attempts LIMIT 0')
                cursor.execute("SELECT has_table_privilege(current_user, 'public.login_attempts', 'INSERT'), "
                               "has_table_privilege(current_user, 'public.login_attempts', 'UPDATE')")
                insert, update = cursor.fetchone()
                print('Database check: CONNECTED_READABLE')
                print('Counter INSERT granted:', insert)
                print('Counter UPDATE granted:', update)
                print('Write/RLS/concurrency check: NOT_TESTED')
                return 0 if insert and update else 1
    except Exception as error:
        # SQLSTATE is mapped to constants; neither error text nor its fields are printed.
        code = getattr(error, 'sqlstate', None)
        category = {
            '28P01': 'DATABASE_PASSWORD_REJECTED',
            '28000': 'DATABASE_AUTH_REJECTED',
            '42501': 'PERMISSION_DENIED',
            '42P01': 'TABLE_MISSING',
            '42703': 'COLUMN_MISSING',
            '57014': 'QUERY_TIMEOUT',
        }.get(code)
        if category is None:
            category = connection_failure_category(error)
        print('Database check:', category)
        return 1


if __name__ == '__main__':
    sys.exit(main())

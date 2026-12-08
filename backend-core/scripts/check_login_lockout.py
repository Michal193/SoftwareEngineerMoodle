"""Check login reset and lockout on a disposable local Moodle test account."""
from getpass import GetPassWarning, getpass
from http.client import HTTPConnection, HTTPException
import json
from secrets import token_urlsafe
import warnings


def main():
    print('This check locks the selected account. Use a separate disposable Moodle test account.')
    if input('Type LOCK-TEST to confirm: ').strip() != 'LOCK-TEST':
        return 1

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            email = getpass('Test account email: ').strip()
            password = getpass('Test account correct password: ')
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print('INPUT_CANCELLED_OR_TERMINAL_REQUIRED')
        return 1
    if not email or not password:
        print('INPUT_REQUIRED')
        return 1

    incorrect_password = token_urlsafe(32)
    connection = HTTPConnection('127.0.0.1', 8000, timeout=20)
    try:
        for label, candidate, expected in (
            ('Baseline correct password', password, 200),
            ('First failure before reset', incorrect_password, 401),
            ('Second failure before reset', incorrect_password, 401),
            ('Correct password resets the counter', password, 200),
            ('Failure 1 after reset', incorrect_password, 401),
            ('Failure 2 after reset', incorrect_password, 401),
            ('Failure 3 after reset', incorrect_password, 401),
            ('Correct password after lockout', password, 401),
        ):
            body = json.dumps({'username': email, 'password': candidate}).encode()
            connection.request('POST', '/api/core/auth/login', body=body,
                               headers={'Content-Type': 'application/json'})
            response = connection.getresponse()
            response.read()
            print(f'{label}: HTTP {response.status}', flush=True)
            if response.status != expected:
                print('LOCKOUT_CHECK_STOPPED')
                return 1
    except (OSError, HTTPException):
        print('REQUEST_FAILED')
        return 1
    finally:
        connection.close()
    print('LOCKOUT_CHECK_PASSED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

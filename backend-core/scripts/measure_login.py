"""Measure a single login request against the local Core API."""
from getpass import GetPassWarning, getpass
from http.client import HTTPConnection, HTTPException
import json
from time import perf_counter
import warnings


LOGIN_BUDGET_SECONDS = 2


def main():
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            username = getpass('Test account email: ').strip()
            password = getpass('Test account password: ')
    except GetPassWarning:
        print('Login timing: TERMINAL_REQUIRED')
        return 1
    except (EOFError, KeyboardInterrupt):
        print('Login timing: INPUT_CANCELLED')
        return 1
    if not username or not password:
        print('Login timing: INPUT_REQUIRED')
        return 1

    body = json.dumps({'username': username, 'password': password}).encode()
    connection = HTTPConnection('127.0.0.1', 8000, timeout=20)
    started = perf_counter()
    try:
        connection.request('POST', '/api/core/auth/login', body=body,
                           headers={'Content-Type': 'application/json'})
        response = connection.getresponse()
        response.read()
        elapsed = perf_counter() - started
    except (OSError, HTTPException):
        print('Login timing: REQUEST_FAILED')
        return 1
    finally:
        connection.close()

    print(f'HTTP {response.status} in {elapsed:.3f} seconds')
    if response.status != 200:
        print('Login timing: LOGIN_UNSUCCESSFUL')
        return 1
    within_budget = elapsed <= LOGIN_BUDGET_SECONDS
    print('Login timing:', 'WITHIN_BUDGET' if within_budget else 'OVER_BUDGET')
    return 0 if within_budget else 1


if __name__ == '__main__':
    raise SystemExit(main())

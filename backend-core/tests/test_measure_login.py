from unittest.mock import Mock

import pytest

from scripts import measure_login


@pytest.mark.parametrize('status, elapsed, label, exit_code', [
    (200, 2.0, 'WITHIN_BUDGET', 0),
    (200, 2.1, 'OVER_BUDGET', 1),
    (401, 0.1, 'LOGIN_UNSUCCESSFUL', 1),
    (503, 0.1, 'LOGIN_UNSUCCESSFUL', 1),
])
def test_timing_classifies_single_request_without_printing_body(
        monkeypatch, capsys, status, elapsed, label, exit_code):
    connection = Mock()
    connection.getresponse.return_value.status = status
    connection.getresponse.return_value.read.return_value = b'private-response'
    connect = Mock(return_value=connection)
    monkeypatch.setattr(measure_login, 'HTTPConnection', connect)
    credentials = iter(['test@example.invalid', 'private-password'])
    monkeypatch.setattr(measure_login, 'getpass', lambda prompt: next(credentials))
    times = iter([0, elapsed])
    monkeypatch.setattr(measure_login, 'perf_counter', lambda: next(times))

    assert measure_login.main() == exit_code
    connect.assert_called_once_with('127.0.0.1', 8000, timeout=20)
    connection.request.assert_called_once()
    assert connection.request.call_args.args == ('POST', '/api/core/auth/login')
    connection.getresponse.return_value.read.assert_called_once()
    connection.close.assert_called_once()
    assert capsys.readouterr().out.splitlines() == [
        f'HTTP {status} in {elapsed:.3f} seconds', f'Login timing: {label}',
    ]

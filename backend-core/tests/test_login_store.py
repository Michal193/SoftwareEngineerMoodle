from unittest.mock import MagicMock, Mock

import pytest

from app.data.login_store import PostgresLoginStore


@pytest.mark.parametrize('count, new_count, operations', [
    (0, 0, ['select']),
    (2, 0, ['select', 'update']),
    (2, 3, ['select', 'update']),
])
def test_existing_counter_uses_only_needed_queries(count, new_count, operations):
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'failed_attempts': count, 'locked': False}
    with PostgresLoginStore(connection).transaction('account-id') as state:
        state.failed_attempts = new_count
        state.locked = new_count == 3
    assert [call.args[0].split()[0] for call in connection.execute.call_args_list] == operations
    if new_count != count:
        assert connection.execute.call_args.args[1] == (new_count, new_count == 3, 'account-id')


def test_missing_row_is_inserted_then_locked_before_count_is_used():
    connection = Mock()
    connection.execute.return_value.fetchone.side_effect = [None, {'failed_attempts': 1, 'locked': False}]
    with PostgresLoginStore(connection).transaction('account-id') as state:
        assert state.failed_attempts == 1
    queries = [call.args[0] for call in connection.execute.call_args_list]
    assert [query.split()[0] for query in queries] == ['select', 'insert', 'select']
    assert 'on conflict (user_id) do nothing' in queries[1]
    assert queries[2].endswith('for update')


def test_login_connections_are_reused_and_replaced_when_secret_changes(monkeypatch, tmp_path):
    from app.data import login_store

    secret = tmp_path / 'login-secret'
    monkeypatch.setattr(login_store, 'LOGIN_DATABASE_SECRET', secret)
    monkeypatch.setattr(login_store, '_pool', None)
    first_pool = MagicMock(conninfo='synthetic-dsn-first')
    second_pool = MagicMock(conninfo='synthetic-dsn-second')
    factory = Mock(side_effect=[first_pool, second_pool])
    monkeypatch.setattr(login_store, 'ConnectionPool', factory)

    secret.write_text('synthetic-dsn-first')
    for _ in range(2):
        with login_store.login_connection():
            pass
    assert factory.call_count == 1
    assert first_pool.connection.call_count == 2
    assert factory.call_args.kwargs['kwargs']['sslmode'] == 'require'

    secret.write_text('synthetic-dsn-second')
    with login_store.login_connection():
        pass
    first_pool.close.assert_called_once()
    second_pool.connection.assert_called_once()
    login_store.close_login_pool()
    second_pool.close.assert_called_once()


def test_login_pool_failure_does_not_expose_connection_details(monkeypatch, tmp_path):
    from app.data import login_store
    from app.services.auth_service import AuthenticationUnavailable

    monkeypatch.setattr(login_store, 'LOGIN_DATABASE_SECRET', tmp_path / 'missing')
    monkeypatch.setenv('LOGIN_DATABASE_URL', 'synthetic-dsn')
    monkeypatch.setattr(login_store, '_pool', None)
    monkeypatch.setattr(login_store, 'ConnectionPool', Mock(side_effect=RuntimeError('connection detail')))

    with pytest.raises(AuthenticationUnavailable) as error:
        with login_store.login_connection():
            pytest.fail('A failed pool must not return a connection')
    assert 'connection detail' not in str(error.value)

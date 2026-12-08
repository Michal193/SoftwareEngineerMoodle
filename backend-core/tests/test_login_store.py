from unittest.mock import Mock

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

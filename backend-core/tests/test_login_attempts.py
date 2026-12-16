from contextlib import contextmanager
from copy import deepcopy
import pytest
from app.services.login_attempts import LoginState, authenticate_under_lock
from app.services.auth_service import InvalidCredentials, AuthenticationUnavailable


class TestStore:
    """Test-only transactional fake. This is NOT production persistence."""
    __test__ = False
    def __init__(self): self.saved = LoginState()
    @contextmanager
    def transaction(self, account_id):
        state = deepcopy(self.saved)
        yield state
        self.saved = state


class Provider:
    def __init__(self, error=None): self.calls = 0; self.error = error
    def authenticate(self, account_id, password):
        self.calls += 1
        if self.error: raise self.error
        return {'access_token': 'test-only-token'}


def test_three_failures_lock_and_block_even_correct_password():
    store, bad = TestStore(), Provider(InvalidCredentials())
    for count in range(1, 4):
        with pytest.raises(InvalidCredentials): authenticate_under_lock('user', 'wrong', bad, store, email='test@example.com')
        assert store.saved.failed_attempts == count
        assert store.saved.locked == (count == 3)
    good = Provider()
    with pytest.raises(InvalidCredentials): authenticate_under_lock('user', 'correct', good, store, email='test@example.com')
    assert good.calls == 0
    assert store.saved.failed_attempts == 3


def test_success_resets_failed_attempts():
    store = TestStore()
    store.saved.failed_attempts = 2
    assert authenticate_under_lock('user', 'correct', Provider(), store, email='test@example.com')['access_token']
    assert store.saved == LoginState()


def test_provider_outage_does_not_count_as_wrong_password():
    store = TestStore()
    with pytest.raises(AuthenticationUnavailable):
        authenticate_under_lock('user', 'correct', Provider(AuthenticationUnavailable()), store, email='test@example.com')
    assert store.saved == LoginState()


def test_commit_failure_never_returns_session():
    class Broken(TestStore):
        @contextmanager
        def transaction(self, account_id):
            yield LoginState()
            raise AuthenticationUnavailable()
    with pytest.raises(AuthenticationUnavailable):
        authenticate_under_lock('user', 'correct', Provider(), Broken(), email='test@example.com')

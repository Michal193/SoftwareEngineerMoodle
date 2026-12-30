"""Integration boundary tests with test-only database/provider substitutes."""
from contextlib import contextmanager
from copy import deepcopy
import pytest
from app.data import auth_repository as module
from app.services.auth_service import AccountInactive, InvalidCredentials, AuthenticationUnavailable
from app.services.login_attempts import LoginState


class Connection:
    def __init__(self):
        self.profile = {'id': 'test-id', 'email': 'test@example.invalid', 'role': 'student', 'status': 'active'}
        self.saved = LoginState()
        self.commits = 0
        self.fail_commit = False
    def execute(self, sql, params):
        self.params = params
        return self
    def fetchone(self): return self.profile


@pytest.fixture
def setup(monkeypatch):
    connection = Connection()
    @contextmanager
    def connect():
        old = deepcopy(connection.saved)
        try:
            yield connection
            if connection.fail_commit: raise AuthenticationUnavailable()
        except Exception:
            connection.saved = old
            raise
        else:
            connection.commits += 1
    class Store:
        def __init__(self, actual): assert actual is connection
        @contextmanager
        def transaction(self, account):
            assert account == 'test-id'
            yield connection.saved
    class Provider:
        calls = 0
        signed_out = []
        error = None
        user_id = 'test-id'
        def authenticate(self, email, password):
            Provider.calls += 1
            assert email == 'test@example.invalid'
            assert password == ' untouched '
            if Provider.error: raise Provider.error
            return {'access_token': 'test-token', 'token_type': 'bearer', 'expires_in': 3600,
                    'user': {'id': Provider.user_id}}
        def sign_out(self, access_token):
            Provider.signed_out.append(access_token)
    monkeypatch.setattr(module, 'login_connection', connect)
    monkeypatch.setattr(module, 'PostgresLoginStore', Store)
    monkeypatch.setattr(module, 'SupabasePasswordProvider', Provider)
    return connection, Provider


def login():
    return module.SupabaseAuthRepository().authenticate_with_lockout(
        ' TEST@example.invalid ', ' untouched ', max_failures=3)


def test_real_adapter_enriches_session_from_trusted_profile(setup):
    connection, provider = setup
    connection.saved.failed_attempts = 2
    assert login()['user'] == {'id': 'test-id', 'username': 'test@example.invalid', 'role': 'student'}
    assert connection.commits == 1
    assert connection.saved.failed_attempts == 0


def test_rejected_attempts_commit_and_lockout_skips_provider(setup):
    connection, provider = setup
    provider.error = InvalidCredentials()
    for attempt in range(1, 4):
        with pytest.raises(InvalidCredentials): login()
        assert connection.saved.failed_attempts == attempt
        assert connection.commits == attempt
    provider.error = None
    with pytest.raises(InvalidCredentials): login()
    assert provider.calls == 3


def test_unknown_profile_rejects_before_provider(setup):
    connection, provider = setup
    connection.profile = None
    with pytest.raises(InvalidCredentials): login()
    assert provider.calls == 0


@pytest.mark.parametrize('status', ['inactive', 'blocked'])
def test_inactive_account_with_correct_password_gets_no_session(setup, status):
    """AB#245: a clear reason, no session returned, and the provider session is closed."""
    connection, provider = setup
    connection.profile.update(role='lecturer', status=status)
    with pytest.raises(AccountInactive): login()
    assert provider.signed_out == ['test-token']
    assert connection.commits == 0


def test_inactive_account_with_wrong_password_does_not_reveal_status(setup):
    connection, provider = setup
    connection.profile['status'] = 'inactive'
    provider.error = InvalidCredentials()
    for attempt in range(1, 4):
        with pytest.raises(InvalidCredentials) as raised: login()
        assert not isinstance(raised.value, AccountInactive)
        assert connection.saved.failed_attempts == attempt
    # Locked: even the correct password now gets only the generic error.
    provider.error = None
    with pytest.raises(InvalidCredentials) as raised: login()
    assert not isinstance(raised.value, AccountInactive)
    assert provider.calls == 3


def test_blocked_profile_with_wrong_password_returns_generic_rejection(setup):
    connection, provider = setup
    connection.profile['status'] = 'blocked'
    provider.error = InvalidCredentials()
    with pytest.raises(InvalidCredentials): login()
    assert connection.saved.failed_attempts == 1


def test_blocked_profile_with_verified_password_cannot_receive_session(setup):
    connection, provider = setup
    connection.profile.update(status='blocked', is_2fa_enabled=True)
    with pytest.raises(AccountInactive): login()
    assert provider.calls == 1
    assert connection.commits == 0


def test_outage_rolls_back_instead_of_counting_password_failure(setup):
    connection, provider = setup
    provider.error = AuthenticationUnavailable()
    with pytest.raises(AuthenticationUnavailable): login()
    assert connection.saved.failed_attempts == 0
    assert connection.commits == 0


def test_outage_preserves_two_existing_failures(setup):
    connection, provider = setup
    connection.saved.failed_attempts = 2
    provider.error = AuthenticationUnavailable()
    with pytest.raises(AuthenticationUnavailable): login()
    assert connection.saved == LoginState(failed_attempts=2)
    assert connection.commits == 0


def test_failed_commit_on_third_rejection_does_not_persist_lock(setup):
    connection, provider = setup
    connection.saved.failed_attempts = 2
    connection.fail_commit = True
    provider.error = InvalidCredentials()
    with pytest.raises(AuthenticationUnavailable): login()
    assert connection.saved == LoginState(failed_attempts=2)
    assert connection.commits == 0


def test_profile_deactivated_during_provider_call_cannot_receive_session(setup, monkeypatch):
    connection, provider = setup
    connection.saved.failed_attempts = 2
    original = provider.authenticate
    def authenticate(self, email, password):
        session = original(self, email, password)
        connection.profile['status'] = 'inactive'
        return session
    monkeypatch.setattr(provider, 'authenticate', authenticate)
    with pytest.raises(AccountInactive): login()
    assert provider.calls == 1
    assert provider.signed_out == ['test-token']
    assert connection.saved == LoginState(failed_attempts=2)
    assert connection.commits == 0


@pytest.mark.parametrize('failure', ['commit', 'identity', 'role'])
def test_session_cannot_escape_failed_commit_or_untrusted_profile(setup, failure):
    connection, provider = setup
    if failure == 'commit': connection.fail_commit = True
    elif failure == 'identity': provider.user_id = 'someone-else'
    else: connection.profile['role'] = 'unknown'
    with pytest.raises(AuthenticationUnavailable): login()
    assert connection.commits == 0

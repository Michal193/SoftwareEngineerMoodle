from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock
import pytest
from app.data import email_otp_store as module
from app.services.email_otp import Challenge, OTPError


@pytest.fixture
def setup(monkeypatch):
    conn = Mock()
    commits = []
    @contextmanager
    def connect():
        yield conn
        commits.append(True)
    monkeypatch.setattr(module, 'login_connection', connect)
    now = datetime.now(timezone.utc)
    challenge = Challenge('u1', 'login', 'test@example.invalid', 'a'*64, 'b'*64, 'c'*64,
                          now+timedelta(minutes=5), now)
    return conn, commits, challenge


def test_start_lock_order_and_persistence(setup):
    conn, commits, challenge = setup
    conn.execute.return_value.fetchone.side_effect = [{'email': challenge.email, 'status': 'active'}, None]
    with module.PostgresOTPStore().for_account('u1', 'login') as tx:
        assert tx.active and tx.challenge is None
        tx.save(challenge)
    assert commits == [True]
    calls = conn.execute.call_args_list
    assert 'profiles' in calls[0].args[0] and 'for update' in calls[0].args[0]
    assert 'email_otp_challenges' in calls[1].args[0] and 'for update' in calls[1].args[0]
    assert calls[2].args[1] == asdict(challenge)


def test_challenge_lookup_and_domain_error_commits(setup):
    conn, commits, challenge = setup
    conn.execute.return_value.fetchone.side_effect = [dict(user_id='u1', purpose='login'),
        {'email': challenge.email, 'status': 'active'}, asdict(challenge)]
    with pytest.raises(OTPError):
        with module.PostgresOTPStore().for_challenge(challenge.challenge_hash) as tx:
            assert tx.challenge == challenge
            raise OTPError('OTP_INVALID')
    assert commits == [True]


@pytest.mark.parametrize('found', [True, False])
def test_lost_or_replaced_challenge_not_returned(setup, found):
    conn, _, challenge = setup
    row = asdict(challenge) | {'challenge_hash': 'd'*64}
    conn.execute.return_value.fetchone.side_effect = ([dict(user_id='u1', purpose='login'),
        {'email': challenge.email, 'status': 'active'}, row] if found else [None])
    with module.PostgresOTPStore().for_challenge('a'*64) as tx:
        assert tx.challenge is None


def test_start_domain_error_commits(setup):
    conn, commits, challenge = setup
    conn.execute.return_value.fetchone.side_effect = [None, None]
    with pytest.raises(OTPError):
        with module.PostgresOTPStore().for_account('missing', 'login') as tx:
            assert not tx.active
            raise OTPError('ACCOUNT_INACTIVE')
    assert commits == [True]

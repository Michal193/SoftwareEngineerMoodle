"""HTTP integration with synthetic Auth, email, and transactional data adapters."""
import base64
import json
import time
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock
from contextlib import contextmanager
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.api.auth_routes import get_auth_repository
from app.api.profile_routes import get_identity_repository
from app.api.two_factor_routes import get_two_factor_factory
from app.services.auth_service import AuthenticationUnavailable
from app.services.email_otp import EmailOTP
from app.services.two_factor_service import TwoFactorService
from app.data.identity_repository import InvalidSession
from tests.test_email_otp import Store

USER, OTHER, SID, LOGIN_SID = (str(uuid4()) for _ in range(4))
BASE = '/api/core/auth'
client = TestClient(app)


def fake_jwt(user, sid, expiry=None):
    claims = {'sub': user, 'session_id': sid, 'exp': int(time.time())+600 if expiry is None else expiry}
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    return f'fixture.{encoded}.signature'


class FlowStore(Store):
    def __init__(self):
        super().__init__()
        self.profiles = {USER: ('first@example.invalid', True), OTHER: ('other@example.invalid', True)}
        self.settings = {USER: False, OTHER: False}

    class Tx(Store.Tx):
        @property
        def profile(self):
            return {'role': 'student', 'is_2fa_enabled': self.store.settings.get(self.key[0], False)}


class Sessions:
    def __init__(self):
        self.pending = {}
        self.verified = set()
    def require_rollout(self, tx): pass
    def save_pending(self, tx, challenge, token, expiry):
        self.pending[challenge.challenge_hash] = token
    def pending_token(self, tx, challenge):
        return self.pending[challenge.challenge_hash]
    def delete_pending(self, tx, user_id):
        self.pending.clear()
    def mark_verified(self, tx, user_id, sid, expiry):
        self.verified.add((user_id, sid))
    def set_enabled(self, tx, user_id, enabled):
        tx.store.settings[user_id] = enabled
    def is_verified(self, tx, user_id, sid):
        return (user_id, sid) in self.verified
    def revoke(self, tx, user_id):
        self.verified = {entry for entry in self.verified if entry[0] != user_id}


@pytest.fixture
def flow():
    store, sessions, mail, clock = FlowStore(), Sessions(), Mock(), [datetime.now(timezone.utc)]
    codes = iter(['012345', '654321', '123456', '222222'])
    otp = EmailOTP(store, mail, b't'*32, clock=lambda: clock[0], code_factory=lambda: next(codes))
    first, second, other = fake_jwt(USER, SID), fake_jwt(USER, LOGIN_SID), fake_jwt(OTHER, str(uuid4()))
    class Identity:
        def current_user(self, token):
            if token in (first, second): return {'id': USER}
            if token == other: return {'id': OTHER}
            raise InvalidSession()
    identity = Identity()
    service = TwoFactorService(otp, sessions, identity)
    class Repo:
        def authenticate_with_lockout(self, *args, **kwargs):
            return {'access_token': second, 'token_type': 'bearer', 'expires_in': 600,
                    'user': {'id': USER, 'username': 'first@example.invalid', 'role': 'student'},
                    'requires_2fa': store.settings[USER]}
    app.dependency_overrides[get_auth_repository] = Repo
    app.dependency_overrides[get_identity_repository] = lambda: identity
    app.dependency_overrides[get_two_factor_factory] = lambda: lambda: service
    try:
        yield store, sessions, mail, clock, first, second, other
    finally:
        for dep in (get_auth_repository, get_identity_repository, get_two_factor_factory):
            app.dependency_overrides.pop(dep, None)


def headers(token):
    return {'Authorization': f'Bearer {token}'}


def login():
    return client.post(BASE+'/login', json={'username': 'first@example.invalid', 'password': 'test-only'})


def post(path, body=None, token=None):
    return client.post(BASE+'/2fa/'+path, json=body, headers=headers(token) if token else {})


def test_enroll_then_login_verify_resend_and_disable(flow):
    store, sessions, mail, clock, first, second, other = flow
    assert login().json()['access_token'] == second
    assert post('enrollment/start').status_code == 401
    started = post('enrollment/start', token=first)
    assert started.status_code == 200
    challenge = started.json()['challenge_id']
    assert not store.settings[USER]
    assert post('enrollment/verify', {'challenge_id': challenge, 'code': '012345'}, other).status_code == 403
    assert post('enrollment/verify', {'challenge_id': challenge, 'code': '000000'}, first).status_code == 400
    response = post('enrollment/verify', {'challenge_id': challenge, 'code': '012345'}, first)
    assert response.json() == {'is_2fa_enabled': True}
    assert sessions.is_verified(None, USER, SID)
    assert client.get(BASE+'/2fa/settings', headers=headers(first)).json() == {'is_2fa_enabled': True}
    # A first-factor-only token cannot disable 2FA.
    assert client.delete(BASE+'/2fa/settings', headers=headers(second)).status_code == 403
    response = login()
    assert response.status_code == 200
    pending = response.json()
    assert pending['status'] == 'PENDING_2FA'
    assert 'access_token' not in pending and second not in response.text
    assert response.headers['cache-control'] == 'no-store'
    payload = {'challenge_id': pending['challenge_id']}
    assert post('login/resend', payload).status_code == 429
    clock[0] += timedelta(seconds=30)
    assert post('login/resend', payload).status_code == 200
    assert post('login/verify', payload | {'code': '654321'}).status_code == 400
    response = post('login/verify', payload | {'code': '123456'})
    assert response.status_code == 200
    assert response.json()['access_token'] == second
    assert sessions.is_verified(None, USER, LOGIN_SID)
    assert post('login/verify', payload | {'code': '123456'}).status_code == 400
    assert client.delete(BASE+'/2fa/settings', headers=headers(second)).json() == {'is_2fa_enabled': False}
    assert not store.settings[USER] and not sessions.verified


def test_enrolled_login_fails_closed_if_rollout_disabled(flow):
    store, *_ = flow
    store.settings[USER] = True
    def unavailable():
        raise AuthenticationUnavailable()
    app.dependency_overrides[get_two_factor_factory] = lambda: unavailable
    response = login()
    assert response.status_code == 503
    assert 'access_token' not in response.text


def test_expired_challenge_and_invalid_payload(flow):
    store, _, _, clock, *_ = flow
    store.settings[USER] = True
    pending = login().json()
    payload = {'challenge_id': pending['challenge_id']}
    clock[0] += timedelta(minutes=5)
    assert post('login/verify', payload | {'code': '012345'}).status_code == 410
    response = post('login/verify', payload | {'code': 'do-not-echo'})
    assert response.status_code == 422 and 'do-not-echo' not in response.text


def test_expired_enrollment_does_not_change_profile_setting(flow):
    store, sessions, mail, clock, first, _, _ = flow
    assert client.get(BASE+'/2fa/settings', headers=headers(first)).json() == {'is_2fa_enabled': False}
    started = post('enrollment/start', token=first)
    assert started.status_code == 200
    mail.send.assert_called_once_with('first@example.invalid', '012345')
    clock[0] += timedelta(minutes=5)
    payload = {'challenge_id': started.json()['challenge_id'], 'code': '012345'}
    expired = post('enrollment/verify', payload, first)
    assert expired.status_code == 410
    assert expired.json() == {'detail': {'code': 'OTP_EXPIRED'}}
    assert not store.settings[USER]
    assert not sessions.verified

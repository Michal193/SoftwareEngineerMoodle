import json

import pytest
import httpx
from app.data.password_provider import SupabasePasswordProvider, _password_http
from app.services.auth_service import InvalidCredentials, AuthenticationUnavailable


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'anon-test-key')


def test_real_provider_payload_and_minimal_result(configured, monkeypatch):
    def send(request):
        assert request.method == 'POST'
        assert str(request.url) == 'https://test.supabase.co/auth/v1/token?grant_type=password'
        assert json.loads(request.content) == {'email': 'test@example.com', 'password': ' untouched '}
        assert 'cookie' not in request.headers
        return httpx.Response(200, json={'access_token': 'test-token', 'token_type': 'bearer', 'expires_in': 3600,
                                        'user': {'id': 'test-id', 'user_metadata': {'role': 'admin'}}})
    monkeypatch.setattr(_password_http, 'send', send)
    session = SupabasePasswordProvider().authenticate('test@example.com', ' untouched ')
    assert session['user'] == {'id': 'test-id'}


@pytest.mark.parametrize('status,code,error', [(400, 'invalid_credentials', InvalidCredentials),
                                              (400, 'email_not_confirmed', AuthenticationUnavailable),
                                              (429, 'over_request_rate_limit', AuthenticationUnavailable),
                                              (503, 'unexpected_failure', AuthenticationUnavailable)])
def test_provider_errors_are_sanitized(configured, monkeypatch, status, code, error):
    monkeypatch.setattr(_password_http, 'send', lambda *a, **kw: httpx.Response(status, json={'code': code, 'message': 'private'}))
    with pytest.raises(error) as raised:
        SupabasePasswordProvider().authenticate('test@example.com', 'test')
    assert 'private' not in str(raised.value)


def test_bad_provider_success_is_rejected(configured, monkeypatch):
    monkeypatch.setattr(_password_http, 'send', lambda *a, **kw: httpx.Response(200, json={'access_token': 'test'}))
    with pytest.raises(AuthenticationUnavailable): SupabasePasswordProvider().authenticate('test@example.com', 'test')


@pytest.mark.parametrize('expires', [True, 1.5, float('inf'), float('nan'), '3600', 0, -1])
def test_invalid_expiry_is_rejected_before_resetting_login_counter(configured, monkeypatch, expires):
    from app.services.login_attempts import LoginState, authenticate_under_lock
    from contextlib import contextmanager

    class Store:
        state = LoginState(failed_attempts=2)

        @contextmanager
        def transaction(self, account_id):
            yield self.state

    store = Store()
    monkeypatch.setattr(_password_http, 'send', lambda *a, **kw: httpx.Response(200, json={
        'access_token': 'test-token', 'token_type': 'bearer', 'expires_in': 3600,
        'user': {'id': 'test-id'}}))
    # Set directly so NaN/Infinity don't depend on JSON encoder behavior.
    original_json = httpx.Response.json
    def response_json(response, **kwargs):
        data = original_json(response, **kwargs)
        data['expires_in'] = expires
        return data
    monkeypatch.setattr(httpx.Response, 'json', response_json)
    with pytest.raises(AuthenticationUnavailable):
        authenticate_under_lock('test-id', 'test', SupabasePasswordProvider(), store,
                                email='test@example.com')
    assert store.state == LoginState(failed_attempts=2)

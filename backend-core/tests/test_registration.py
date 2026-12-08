import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services.registration_service import register, InvalidRegistration

client = TestClient(app)
PAYLOAD = {"first_name": "Test", "last_name": "User", "national_id": "012345678", "email": "test@example.com", "password": "testing123"}


def test_registration_without_configuration(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    assert client.post('/api/core/auth/register', json=PAYLOAD).status_code == 503


@pytest.mark.parametrize('password', ['short1', 'abcdefgh', '12345678'])
def test_password_policy_rejects_before_provider(password):
    class NeverCalled:
        def create_account(self, *args):
            raise AssertionError('Invalid input must not reach provider')
    with pytest.raises(InvalidRegistration):
        register('Test', 'User', '012345678', 'test@example.com', password, NeverCalled())


def test_registration_normalization():
    class Recorder:
        def create_account(self, *args):
            assert args == ('Test', 'User', '012345678', 'test@example.com', ' testing123 ')
    register(' Test ', ' User ', '012345678', ' TEST@example.com ', ' testing123 ', Recorder())


def test_registration_rejects_role_and_does_not_echo_password():
    response = client.post('/api/core/auth/register', json={**PAYLOAD, 'role': 'admin'})
    assert response.status_code == 422
    assert PAYLOAD['password'] not in response.text


@pytest.mark.parametrize('identities', [{}, {'identities': [{'provider': 'email'}]}])
def test_provider_signup_returns_acceptance(monkeypatch, identities):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'test-anon-key')
    def post(url, **kwargs):
        assert url.endswith('/auth/v1/signup')
        assert kwargs['json']['data'] == {'first_name': 'Test', 'last_name': 'User', 'national_id': '012345678'}
        return httpx.Response(200, json={'id': 'test-id', **identities})
    monkeypatch.setattr(httpx, 'post', post)
    response = client.post('/api/core/auth/register', json=PAYLOAD)
    assert response.status_code == 202
    assert response.json()['status'] == 'accepted'
    assert 'access_token' not in response.text

@pytest.mark.parametrize('national_id', ['', '12345678', '1234567890', 'abcdefghi', '１２３４５６７８９', None])
def test_national_id_required_and_nine_ascii_digits(national_id):
    response = client.post('/api/core/auth/register', json={**PAYLOAD, 'national_id': national_id})
    assert response.status_code == 422
    assert PAYLOAD['password'] not in response.text


@pytest.mark.parametrize('failure', ['timeout', 'rate_limit', 'database_trigger',
                                    'invalid_json', 'missing_user', 'array_response'])
def test_provider_failure_never_reports_registration_accepted(monkeypatch, failure):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'test-anon-key')

    def post(*args, **kwargs):
        if failure == 'timeout':
            raise httpx.ReadTimeout('private-provider-diagnostic')
        if failure == 'rate_limit':
            return httpx.Response(429, json={'code': 'over_email_send_rate_limit',
                                            'message': 'private-provider-diagnostic'})
        if failure == 'database_trigger':
            return httpx.Response(500, json={'code': 'unexpected_failure',
                                            'message': 'private-provider-diagnostic'})
        if failure == 'invalid_json':
            return httpx.Response(200, text='private-provider-diagnostic')
        return httpx.Response(200, json={} if failure == 'missing_user' else [])

    monkeypatch.setattr(httpx, 'post', post)
    response = client.post('/api/core/auth/register', json=PAYLOAD)
    assert response.status_code == 503
    assert response.json() == {'detail': 'שירות ההרשמה אינו זמין כרגע'}
    assert response.headers['cache-control'] == 'no-store'
    assert 'private-provider-diagnostic' not in response.text
    assert PAYLOAD['password'] not in response.text


@pytest.mark.parametrize('status, body', [
    (400, {'error_code': 'user_already_exists', 'message': 'private-provider-diagnostic'}),
    (409, {'code': 'email_exists'}),
    (422, {'code': 'email_exists'}),
    (200, {'id': 'private-user-id', 'identities': []}),
    (200, {'user': {'id': 'private-user-id', 'identities': []}}),
])
def test_provider_duplicate_returns_conflict(monkeypatch, status, body):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'test-anon-key')
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: httpx.Response(status, json=body))
    response = client.post('/api/core/auth/register', json=PAYLOAD)
    assert response.status_code == 409
    assert response.json() == {'detail': 'כתובת האימייל כבר רשומה במערכת. נסי להתחבר.'}
    assert response.headers['cache-control'] == 'no-store'


def test_provider_signup_does_not_expose_session(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'test-anon-key')
    body = {'user': {'id': 'private-user-id'}, 'access_token': 'private-access-token',
            'refresh_token': 'private-refresh-token'}
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: httpx.Response(200, json=body))
    response = client.post('/api/core/auth/register', json=PAYLOAD)
    assert response.status_code == 202
    assert response.json()['status'] == 'accepted'
    assert 'private-' not in response.text

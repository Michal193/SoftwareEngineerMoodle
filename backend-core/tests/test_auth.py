from fastapi.testclient import TestClient
import pytest
from app.main import app
from app.api.auth_routes import get_auth_repository
from app.services.auth_service import AccountInactive, InvalidCredentials

client = TestClient(app)


def test_unconfigured_authentication_fails_closed():
    response = client.post("/api/core/auth/login", json={"username": "test", "password": "test"})
    assert response.status_code == 503
    assert "access_token" not in response.json()


def test_invalid_credentials_are_generic():
    class RejectingRepository:
        def authenticate_with_lockout(self, username, password, *, max_failures):
            assert username == "test"
            assert max_failures == 3
            raise InvalidCredentials()
    app.dependency_overrides[get_auth_repository] = RejectingRepository
    try:
        response = client.post("/api/core/auth/login", json={"username": " test ", "password": "test"})
        assert response.status_code == 401
        assert response.json() == {"detail": "שם משתמש או סיסמה שגויים"}
    finally:
        app.dependency_overrides.pop(get_auth_repository, None)


def test_login_success_has_validated_session_and_no_refresh_token():
    class ValidRepository:
        def authenticate_with_lockout(self, *args, **kwargs):
            return {"access_token": "test-token", "refresh_token": "must-not-leak", "token_type": "bearer",
                    "expires_in": 3600, "user": {"id": "test-id", "username": "test", "role": "student"}}
    app.dependency_overrides[get_auth_repository] = ValidRepository
    try:
        response = client.post('/api/core/auth/login', json={'username': 'test', 'password': 'test'})
        assert response.status_code == 200
        assert response.headers['cache-control'] == 'no-store'
        assert 'refresh_token' not in response.json()
    finally:
        app.dependency_overrides.pop(get_auth_repository, None)


def test_malformed_session_never_counts_as_success():
    class Malformed:
        def authenticate_with_lockout(self, *args, **kwargs): return {'access_token': 'test-token'}
    app.dependency_overrides[get_auth_repository] = Malformed
    try:
        response = client.post('/api/core/auth/login', json={'username': 'test', 'password': 'test'})
        assert response.status_code == 503
        assert 'test-token' not in response.text
    finally:
        app.dependency_overrides.pop(get_auth_repository, None)


def test_validation_does_not_echo_password():
    response = client.post('/api/core/auth/login', json={'username': '', 'password': 'do-not-echo-me'})
    assert response.status_code == 422
    assert 'do-not-echo-me' not in response.text


def test_registration_array_does_not_echo_password():
    response = client.post('/api/core/auth/register', json=[{'password': 'do-not-echo-me'}])
    assert response.status_code == 422
    assert 'do-not-echo-me' not in response.text


@pytest.mark.parametrize('path,body', [
    ('login', {'username': 'test', 'password': {'secret': 'do-not-echo-me'}}),
    ('login', {'username': 'test', 'password': 'do-not-echo-me', 'role': 'admin'}),
    ('login', [{'password': 'do-not-echo-me'}]),
    ('register', {'password': 'do-not-echo-me', 'role': 'admin'}),
])
def test_invalid_auth_payloads_are_private_and_never_reach_password_provider(path, body):
    class MustNotAuthenticate:
        def authenticate_with_lockout(self, *args, **kwargs):
            pytest.fail('Invalid request reached password verification')

    app.dependency_overrides[get_auth_repository] = MustNotAuthenticate
    try:
        response = client.post(f'/api/core/auth/{path}', json=body)
        assert response.status_code == 422
        detail = 'הקלט אינו תקין' if path == 'login' else 'פרטי ההרשמה אינם תקינים'
        assert response.json() == {'detail': detail}
        assert 'do-not-echo-me' not in response.text
        assert response.headers['cache-control'] == 'no-store'
    finally:
        app.dependency_overrides.pop(get_auth_repository, None)


def test_inactive_account_gets_403_with_code_and_no_token():
    """AB#245: the exact contract the login screen (AB#254) relies on."""
    class InactiveRepository:
        def authenticate_with_lockout(self, *args, **kwargs): raise AccountInactive()
    app.dependency_overrides[get_auth_repository] = InactiveRepository
    try:
        response = client.post('/api/core/auth/login', json={'username': 'test', 'password': 'test'})
        assert response.status_code == 403
        assert set(response.json()) == {'detail'}
        assert response.json()['detail']['code'] == 'ACCOUNT_INACTIVE'
        assert 'הושבת' in response.json()['detail']['message']
        assert 'token' not in response.text
    finally:
        app.dependency_overrides.pop(get_auth_repository, None)

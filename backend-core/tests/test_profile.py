import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.api.profile_routes import get_identity_repository, get_profile_repository
from app.data.identity_repository import InvalidSession, IdentityUnavailable, SupabaseIdentityRepository

client = TestClient(app)
AUTH = {"Authorization": "Bearer test-only-token"}
PROFILE = {"full_name": "Test", "national_id": "test-only-id", "academic_email": "test@example.com", "mobile": "0501234567"}


@pytest.fixture
def profile_dependencies():
    calls = []
    class Identity:
        def current_user(self, token):
            assert token == 'test-only-token'
            return {"id": "caller-id"}
    class Profiles:
        def get_profile(self, token, user_id):
            calls.append(('get', user_id))
            return {**PROFILE, 'role': 'admin', 'private_extra': 'hidden'}
        def update_mobile(self, token, user_id, mobile):
            calls.append(('update', user_id, mobile))
            return {**PROFILE, 'mobile': mobile}
    app.dependency_overrides[get_identity_repository] = Identity
    app.dependency_overrides[get_profile_repository] = Profiles
    yield calls
    app.dependency_overrides.pop(get_identity_repository, None)
    app.dependency_overrides.pop(get_profile_repository, None)


def test_profile_requires_bearer():
    assert client.get('/api/core/profile').status_code == 401


def test_profile_uses_caller_identity_and_filters_output(profile_dependencies):
    response = client.get('/api/core/profile', headers=AUTH)
    assert response.status_code == 200
    assert response.json() == PROFILE
    assert profile_dependencies == [('get', 'caller-id')]


@pytest.mark.parametrize('field', ['national_id', 'academic_email', 'full_name', 'user_id', 'role'])
def test_profile_rejects_protected_fields(profile_dependencies, field):
    response = client.patch('/api/core/profile', headers=AUTH, json={'mobile': '0501234567', field: 'blocked'})
    assert response.status_code == 422
    assert profile_dependencies == []
    assert 'blocked' not in response.text


def test_update_mobile_normalizes_and_uses_caller(profile_dependencies):
    response = client.patch('/api/core/profile', headers=AUTH, json={'mobile': '+972 50-1234567'})
    assert response.status_code == 200
    assert response.json()['mobile'] == '+972501234567'
    assert profile_dependencies == [('update', 'caller-id', '+972501234567')]


@pytest.mark.parametrize('mobile', ['abc', '123', '12<script>34', '+1234567890123456'])
def test_bad_mobile_is_rejected(profile_dependencies, mobile):
    assert client.patch('/api/core/profile', headers=AUTH, json={'mobile': mobile}).status_code == 422
    assert not profile_dependencies


def test_missing_profile_returns_404(profile_dependencies):
    class Missing:
        def get_profile(self, *args): return None
    app.dependency_overrides[get_profile_repository] = Missing
    assert client.get('/api/core/profile', headers=AUTH).status_code == 404


def test_unconfigured_profile_fails_closed(profile_dependencies):
    app.dependency_overrides.pop(get_profile_repository)
    assert client.get('/api/core/profile', headers=AUTH).status_code == 503


@pytest.mark.parametrize('error,status', [(InvalidSession(), 401), (IdentityUnavailable(), 503)])
def test_identity_errors_do_not_reach_profile(profile_dependencies, error, status):
    class Reject:
        def current_user(self, token): raise error
    app.dependency_overrides[get_identity_repository] = Reject
    assert client.get('/api/core/profile', headers=AUTH).status_code == status
    assert not profile_dependencies


def test_identity_validated_with_provider(monkeypatch):
    monkeypatch.setenv('SUPABASE_URL', 'https://test.supabase.co')
    monkeypatch.setenv('SUPABASE_KEY', 'anon-test-key')
    def get(url, **kwargs):
        assert url.endswith('/auth/v1/user')
        assert kwargs['headers']['Authorization'] == 'Bearer test-only-token'
        return httpx.Response(200, json={'id': 'caller-id', 'user_metadata': {'role': 'admin'}})
    monkeypatch.setattr(httpx, 'get', get)
    assert SupabaseIdentityRepository().current_user('test-only-token') == {'id': 'caller-id'}


def test_profile_available_while_database_rollout_disabled(profile_dependencies, monkeypatch):
    from contextlib import contextmanager
    from app.data import two_factor_sessions

    class DisabledRollout:
        def execute(self, query):
            assert "core_email_2fa_rollout" in query
            return self
        def fetchone(self):
            return {"enabled": False}

    @contextmanager
    def connection():
        yield DisabledRollout()

    monkeypatch.setenv("CORE_EMAIL_2FA_ENABLED", "true")
    monkeypatch.setattr(two_factor_sessions, "login_connection", connection)
    response = client.get("/api/core/profile", headers=AUTH)
    assert response.status_code == 200
    assert response.json() == PROFILE  # unknown 2FA state is omitted, not false
    assert profile_dependencies == [("get", "caller-id")]


def test_profile_does_not_swallow_otp_access_denial(profile_dependencies, monkeypatch):
    from app.data import two_factor_sessions
    from app.services.email_otp import OTPError

    class Denied:
        def status(self, identity):
            raise OTPError("OTP_REQUIRED")

    monkeypatch.setenv("CORE_EMAIL_2FA_ENABLED", "true")
    monkeypatch.setattr(two_factor_sessions, "create_two_factor_service", Denied)
    response = client.get("/api/core/profile", headers=AUTH)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "OTP_REQUIRED"

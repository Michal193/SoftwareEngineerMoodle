"""Tests for #237 - read the user's role from public.profiles using her/his access_token."""
import httpx
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.data import http_client, identity_repository, role_repository
from app.data.role_repository import InvalidAccessToken
from app.services import role_service

client = TestClient(app)
URL = "/api/core/me/role"
AUTH = {"Authorization": "Bearer user-token-123"}
UID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture(autouse=True)
def signed_in_user(monkeypatch):
    """The auth provider recognises the token and says it belongs to UID."""
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user",
                        lambda self, token: {"id": UID})


def profile(monkeypatch, rows):
    monkeypatch.setattr(role_repository, "fetch_profile_rows", lambda token, user_id: rows)


@pytest.mark.parametrize("role", ["student", "lecturer", "teaching_assistant", "admin"])
def test_role_returned_for_each_valid_role(monkeypatch, role):
    profile(monkeypatch, [{"role": role, "status": "active"}])
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 200 and r.json() == {"role": role}


def test_user_without_profile_gets_explicit_error(monkeypatch):
    profile(monkeypatch, [])
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "ROLE_NOT_ASSIGNED"


def test_unknown_role_in_db_fails_closed(monkeypatch):
    profile(monkeypatch, [{"role": "teacher", "status": "active"}])
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "ROLE_NOT_ASSIGNED"


def test_blocked_account_is_rejected(monkeypatch):
    profile(monkeypatch, [{"role": "student", "status": "blocked"}])
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN_ROLE"


def test_missing_authorization_header_returns_401():
    assert client.get(URL).status_code == 401


def test_malformed_authorization_header_returns_401():
    assert client.get(URL, headers={"Authorization": "user-token-123"}).status_code == 401


def test_token_rejected_by_provider_returns_401(monkeypatch):
    def reject(self, token):
        raise identity_repository.InvalidSession()
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user", reject)
    assert client.get(URL, headers=AUTH).status_code == 401


def test_token_rejected_by_database_returns_401(monkeypatch):
    def reject(token, user_id):
        raise InvalidAccessToken("Invalid or expired access token")
    monkeypatch.setattr(role_repository, "fetch_profile_rows", reject)
    assert client.get(URL, headers=AUTH).status_code == 401


def test_identity_service_down_returns_503(monkeypatch):
    def down(self, token):
        raise identity_repository.IdentityUnavailable()
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user", down)
    assert client.get(URL, headers=AUTH).status_code == 503


def test_get_user_role_contract(monkeypatch):
    """docs/auth-contract.md: get_user_role(access_token, user_id) -> str"""
    profile(monkeypatch, [{"role": "lecturer", "status": "active"}])
    assert role_service.get_user_role("user-token-123", UID) == "lecturer"


def test_repository_uses_user_token_and_profiles_table(monkeypatch):
    """The DB request must run as the user (RLS), on public.profiles, never as service_role."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    seen = {}

    def fake_get(url, headers, timeout):
        seen["url"], seen["headers"] = url, headers
        return httpx.Response(200, json=[{"role": "student", "status": "active"}],
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(http_client, "get", fake_get)
    rows = role_repository.fetch_profile_rows("user-token-123", UID)
    assert rows == [{"role": "student", "status": "active"}]
    assert seen["url"].startswith("https://example.supabase.co/rest/v1/profiles?")
    assert f"id=eq.{UID}" in seen["url"]
    assert seen["headers"]["Authorization"] == "Bearer user-token-123"
    assert seen["headers"]["apikey"] == "anon-key"


def test_repository_rejects_a_malformed_user_id(monkeypatch):
    """A user id is put into the query string, so anything that is not a UUID is refused."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    with pytest.raises(InvalidAccessToken):
        role_repository.fetch_profile_rows("user-token-123", "x&role=eq.admin")


def test_repository_maps_401_to_invalid_token(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(http_client, "get", lambda url, headers, timeout: httpx.Response(
        401, json={"message": "JWT expired"}, request=httpx.Request("GET", url)))
    with pytest.raises(InvalidAccessToken):
        role_repository.fetch_profile_rows("expired", UID)

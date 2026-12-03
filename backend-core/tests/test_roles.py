"""Tests for #237 - read the user's role from the DB using her/his access_token."""
import httpx
from fastapi.testclient import TestClient
from app.main import app
from app.data import role_repository
from app.data.role_repository import InvalidAccessToken

client = TestClient(app)
URL = "/api/core/me/role"
AUTH = {"Authorization": "Bearer user-token-123"}


def test_role_returned_for_user_with_role(monkeypatch):
    monkeypatch.setattr(role_repository, "fetch_role_rows", lambda token: [{"role": "teacher"}])
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 200 and r.json() == {"role": "teacher"}


def test_user_without_role_row_gets_explicit_error(monkeypatch):
    monkeypatch.setattr(role_repository, "fetch_role_rows", lambda token: [])
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "ROLE_NOT_ASSIGNED"


def test_missing_authorization_header_returns_401():
    assert client.get(URL).status_code == 401


def test_malformed_authorization_header_returns_401():
    assert client.get(URL, headers={"Authorization": "user-token-123"}).status_code == 401


def test_invalid_token_returns_401(monkeypatch):
    def reject(token):
        raise InvalidAccessToken("Invalid or expired access token")
    monkeypatch.setattr(role_repository, "fetch_role_rows", reject)
    assert client.get(URL, headers=AUTH).status_code == 401


def test_without_supabase_keys_returns_503(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    assert client.get(URL, headers=AUTH).status_code == 503


def test_repository_uses_user_token_not_anon_key(monkeypatch):
    """The DB request must run as the user (RLS), with no custom JWT claim involved."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    seen = {}

    def fake_get(url, headers, timeout):
        seen["url"], seen["headers"] = url, headers
        return httpx.Response(200, json=[{"role": "student"}],
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    rows = role_repository.fetch_role_rows("user-token-123")
    assert rows == [{"role": "student"}]
    assert seen["url"].startswith("https://example.supabase.co/rest/v1/user_roles")
    assert seen["headers"]["Authorization"] == "Bearer user-token-123"
    assert seen["headers"]["apikey"] == "anon-key"


def test_repository_maps_401_to_invalid_token(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(httpx, "get", lambda url, headers, timeout: httpx.Response(
        401, json={"message": "JWT expired"}, request=httpx.Request("GET", url)))
    try:
        role_repository.fetch_role_rows("expired")
        assert False, "expected InvalidAccessToken"
    except InvalidAccessToken:
        pass

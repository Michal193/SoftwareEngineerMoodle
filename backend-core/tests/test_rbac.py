"""Tests for #240 (RBAC guards) and the direct-API part of #257 (unauthorized calls)."""
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.api.rbac import require_roles
from app.data import identity_repository, role_repository
from app.data.role_repository import InvalidAccessToken

client = TestClient(app)
ADMIN_URL = "/api/core/admin/ping"
STAFF_URL = "/api/core/staff/ping"
AUTH = {"Authorization": "Bearer user-token-123"}
UID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture(autouse=True)
def signed_in_user(monkeypatch):
    """The auth provider recognises the token and says it belongs to UID."""
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user",
                        lambda self, token: {"id": UID})


def as_profile(monkeypatch, role, status="active"):
    monkeypatch.setattr(role_repository, "fetch_profile_rows",
                        lambda token, user_id: [{"role": role, "status": status}])


def test_admin_can_open_admin_endpoint(monkeypatch):
    as_profile(monkeypatch, "admin")
    r = client.get(ADMIN_URL, headers=AUTH)
    assert r.status_code == 200 and r.json() == {"ok": True, "role": "admin"}


@pytest.mark.parametrize("role", ["student", "lecturer", "teaching_assistant"])
def test_other_roles_cannot_open_admin_endpoint(monkeypatch, role):
    as_profile(monkeypatch, role)
    r = client.get(ADMIN_URL, headers=AUTH)
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "FORBIDDEN_ROLE"


@pytest.mark.parametrize("role", ["lecturer", "teaching_assistant", "admin"])
def test_staff_roles_can_open_staff_endpoint(monkeypatch, role):
    as_profile(monkeypatch, role)
    assert client.get(STAFF_URL, headers=AUTH).status_code == 200


def test_student_cannot_open_staff_endpoint(monkeypatch):
    as_profile(monkeypatch, "student")
    assert client.get(STAFF_URL, headers=AUTH).status_code == 403


def test_blocked_account_is_rejected_even_with_allowed_role(monkeypatch):
    as_profile(monkeypatch, "admin", status="blocked")
    assert client.get(ADMIN_URL, headers=AUTH).status_code == 403


def test_unknown_role_in_db_is_rejected(monkeypatch):
    as_profile(monkeypatch, "hacker")
    assert client.get(STAFF_URL, headers=AUTH).status_code == 403


def test_user_without_profile_gets_explicit_error(monkeypatch):
    monkeypatch.setattr(role_repository, "fetch_profile_rows", lambda token, user_id: [])
    r = client.get(ADMIN_URL, headers=AUTH)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "ROLE_NOT_ASSIGNED"


def test_missing_token_returns_401():
    assert client.get(ADMIN_URL).status_code == 401


def test_malformed_token_returns_401():
    assert client.get(ADMIN_URL, headers={"Authorization": "user-token-123"}).status_code == 401


def test_invalid_token_returns_401(monkeypatch):
    def reject(token, user_id):
        raise InvalidAccessToken("Invalid or expired access token")
    monkeypatch.setattr(role_repository, "fetch_profile_rows", reject)
    assert client.get(ADMIN_URL, headers=AUTH).status_code == 401


def test_without_supabase_keys_returns_503(monkeypatch):
    monkeypatch.undo()  # use the real identity check, which needs the Supabase keys
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    assert client.get(ADMIN_URL, headers=AUTH).status_code == 503


def test_role_cannot_be_chosen_by_the_client(monkeypatch):
    """A fake role in the query string or a header must not change the decision."""
    as_profile(monkeypatch, "student")
    r = client.get(ADMIN_URL + "?role=admin", headers={**AUTH, "X-Role": "admin"})
    assert r.status_code == 403


def test_require_roles_rejects_a_typo_in_a_role_name():
    with pytest.raises(ValueError):
        require_roles("teacher")

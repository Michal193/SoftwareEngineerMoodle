"""#257 (US 99): unauthorized access attempts by direct API calls.
#239 (US 94): the role returned by login and by /me/role, for all 4 roles.

Fakes only: nothing here talks to the real Supabase project.
The first test walks over EVERY endpoint of the service, so a new endpoint that forgets
its guard fails here until it is protected or deliberately added to PUBLIC."""
import re

import pytest
from fastapi.testclient import TestClient

from app.api.account_guard import get_account_repository
from app.api.auth_routes import get_auth_repository
from app.data import identity_repository, role_repository
from app.main import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer user-token-123"}
UID = "11111111-2222-3333-4444-555555555555"
ROLES = ("student", "lecturer", "teaching_assistant", "admin")

# Endpoints that must work without a login. Everything else has to answer 401.
PUBLIC = {
    ("GET", "/health"),
    ("GET", "/api/core/ping"),
    ("GET", "/api/core/infra-check"),
    ("POST", "/api/core/infra-check"),
    ("POST", "/api/core/auth/login"),
    ("POST", "/api/core/auth/register"),
    ("POST", "/api/core/auth/password-reset"),
    ("POST", "/api/core/auth/password-reset/complete"),
}
ENDPOINTS = sorted((method.upper(), path)
                   for path, methods in app.openapi()["paths"].items() for method in methods)
PROTECTED = [endpoint for endpoint in ENDPOINTS if endpoint not in PUBLIC]


def call(method, path, headers=None):
    body = {} if method in ("GET", "DELETE") else {"json": {}}
    return client.request(method, re.sub(r"\{[^}]*\}", "1", path), headers=headers, **body)


@pytest.fixture
def as_role(monkeypatch):
    """The token is valid and belongs to an active user with the given role."""
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user",
                        lambda self, token: {"id": UID})

    def set_role(role, status="active"):
        monkeypatch.setattr(role_repository, "fetch_profile_rows",
                            lambda token, user_id: [{"role": role, "status": status}])

        class Account:
            def own_account(self, token, user_id):
                return {"role": role, "status": status}
        monkeypatch.setitem(app.dependency_overrides, get_account_repository, Account)
    return set_role


# ---------------------------------------------------------------- #257: no / invalid login

def test_the_public_list_has_no_stale_entries():
    assert PUBLIC <= set(ENDPOINTS)
    assert len(PROTECTED) >= 9


@pytest.mark.parametrize("method, path", PROTECTED)
def test_every_protected_endpoint_answers_401_without_a_token(method, path):
    assert call(method, path).status_code == 401


@pytest.mark.parametrize("header", ["Bearer", "Bearer ", "Basic abc", "user-token-123"])
@pytest.mark.parametrize("method, path", PROTECTED)
def test_a_malformed_authorization_header_answers_401(method, path, header):
    assert call(method, path, {"Authorization": header}).status_code == 401


@pytest.mark.parametrize("method, path", PROTECTED)
def test_a_token_the_provider_rejects_answers_401(monkeypatch, method, path):
    def reject(self, token):
        raise identity_repository.InvalidSession()
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user", reject)
    response = call(method, path, AUTH)
    assert response.status_code == 401
    assert "user-token-123" not in response.text


# ---------------------------------------------------------------- #257: signed in, wrong role

ADMIN_ONLY = [
    ("GET", "/api/core/admin/ping"),
    ("GET", "/api/core/admin/users"),
    ("PUT", "/api/core/admin/users/{user_id}/status"),
    ("POST", "/api/core/admin/users/import"),
    ("POST", "/api/core/admin/users/import/preview"),
    ("GET", "/api/core/audit-log"),
    ("GET", "/api/core/security-log"),
]


def test_every_admin_endpoint_is_covered():
    admin_paths = {e for e in ENDPOINTS if "/admin/" in e[1]}
    assert admin_paths <= set(ADMIN_ONLY)


def request_with_valid_body(method, path):
    """A valid body, so that only the missing permission can stop the request."""
    url = path.replace("{user_id}", UID)
    if path.endswith("/status"):
        return client.request(method, url, headers=AUTH, json={"status": "blocked"})
    if "/import" in path:
        return client.request(method, url, headers=AUTH, files={"file": ("users.csv", b"x", "text/csv")})
    return client.request(method, url, headers=AUTH)


@pytest.mark.parametrize("role", ["student", "lecturer", "teaching_assistant"])
@pytest.mark.parametrize("method, path", ADMIN_ONLY)
def test_only_an_admin_passes_an_admin_endpoint(as_role, role, method, path):
    as_role(role)
    assert request_with_valid_body(method, path).status_code == 403


@pytest.mark.parametrize("method, path", ADMIN_ONLY)
def test_a_blocked_admin_is_refused(as_role, method, path):
    as_role("admin", status="blocked")
    assert request_with_valid_body(method, path).status_code == 403


@pytest.mark.parametrize("role, admin_status, staff_status", [
    ("student", 403, 403), ("lecturer", 403, 200), ("teaching_assistant", 403, 200), ("admin", 200, 200)])
def test_role_matrix(as_role, role, admin_status, staff_status):
    as_role(role)
    assert client.get("/api/core/admin/ping", headers=AUTH).status_code == admin_status
    assert client.get("/api/core/staff/ping", headers=AUTH).status_code == staff_status


def test_a_role_sent_by_the_caller_is_ignored(as_role):
    as_role("student")
    response = client.get("/api/core/admin/ping?role=admin", headers={**AUTH, "X-Role": "admin"})
    assert response.status_code == 403


# ---------------------------------------------------------------- #239: login for all 4 roles

@pytest.mark.parametrize("role", ROLES)
def test_login_and_me_role_agree_for_each_role(monkeypatch, as_role, role):
    class Auth:
        def authenticate_with_lockout(self, username, password, *, max_failures):
            return {"access_token": "user-token-123", "token_type": "bearer", "expires_in": 900,
                    "user": {"id": UID, "username": username, "role": role}}
    monkeypatch.setitem(app.dependency_overrides, get_auth_repository, Auth)
    as_role(role)
    login = client.post("/api/core/auth/login", json={"username": "u@example.test", "password": "pw"})
    assert login.status_code == 200 and login.json()["user"]["role"] == role
    token = login.json()["access_token"]
    me = client.get("/api/core/me/role", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json() == {"role": role}


def test_login_with_an_unknown_role_opens_no_session(monkeypatch):
    class Auth:
        def authenticate_with_lockout(self, username, password, *, max_failures):
            return {"access_token": "t", "token_type": "bearer", "expires_in": 900,
                    "user": {"id": UID, "username": username, "role": "superuser"}}
    monkeypatch.setitem(app.dependency_overrides, get_auth_repository, Auth)
    response = client.post("/api/core/auth/login", json={"username": "u@example.test", "password": "pw"})
    assert response.status_code == 503 and "access_token" not in response.text

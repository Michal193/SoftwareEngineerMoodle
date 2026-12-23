"""Tests for AB#213: an active admin reads the audit log through GET /api/core/audit-log.
Supabase is replaced by fakes. Who may read is enforced in the database
(supabase/tests/audit_log_admin_read_test.sql); here we test the HTTP and service layers."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.audit_routes import get_audit_repository, require_admin
from app.api.profile_routes import get_identity_repository
from app.data import audit_repository
from app.data.audit_repository import AuditLogForbidden, AuditLogUnavailable, SupabaseAuditRepository
from app.data.identity_repository import InvalidSession
from app.main import app

client = TestClient(app)
URL = "/api/core/audit-log"
AUTH = {"Authorization": "Bearer test-only-token"}
USER = "11111111-2222-3333-4444-555555555555"
ROW = {"id": 7, "created_at": "2026-12-19T10:00:00+00:00", "actor_id": USER, "actor_role": "authenticated",
       "action": "profile_update", "target_user_id": USER, "path": None, "method": None,
       "changes": {"mobile_phone": {"old": None, "new": "0501234567"}}}


class Identity:
    def current_user(self, token):
        if token != "test-only-token":
            raise InvalidSession()
        return {"id": "caller-id"}


class FakeLog:
    def __init__(self, rows=None, error=None):
        self.rows, self.error, self.calls = rows if rows is not None else [ROW], error, []

    def read(self, token, limit, before, target):
        self.calls.append((token, limit, before, target))
        if self.error:
            raise self.error
        return self.rows


@pytest.fixture
def use(request):
    """use(FakeLog(...)) puts a fake log behind the endpoint for one test."""
    app.dependency_overrides[get_identity_repository] = Identity
    app.dependency_overrides[require_admin] = lambda: "admin"   # the RBAC check is tested below

    def install(fake):
        app.dependency_overrides[get_audit_repository] = lambda: fake
        return fake

    yield install
    app.dependency_overrides.pop(get_identity_repository, None)
    app.dependency_overrides.pop(get_audit_repository, None)
    app.dependency_overrides.pop(require_admin, None)


# ---------- who may read ----------

def test_no_token_is_401():
    assert client.get(URL).status_code == 401


def test_invalid_token_is_401(use):
    fake = use(FakeLog())
    assert client.get(URL, headers={"Authorization": "Bearer someone-else"}).status_code == 401
    assert fake.calls == []                      # the log was never asked


def test_not_an_active_admin_is_403(use):
    use(FakeLog(error=AuditLogForbidden()))
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 403
    assert "מנהלת" in r.json()["detail"]


def test_admin_reads_rows_with_her_own_token(use):
    fake = use(FakeLog())
    r = client.get(URL, headers=AUTH)
    assert r.status_code == 200
    assert r.json() == {"rows": [ROW], "next_before": None}
    assert fake.calls == [("test-only-token", 100, None, None)]   # her token, never service_role


def test_supabase_down_is_503(use):
    use(FakeLog(error=AuditLogUnavailable()))
    assert client.get(URL, headers=AUTH).status_code == 503


# ---------- paging and filter ----------

def test_full_page_gives_next_before(use):
    rows = [{**ROW, "id": i} for i in (9, 8, 7)]
    fake = use(FakeLog(rows=rows))
    r = client.get(URL, params={"limit": 3, "before": 10, "user_id": USER}, headers=AUTH)
    assert r.json()["next_before"] == 7
    assert fake.calls == [("test-only-token", 3, 10, USER)]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"before": 0}, {"user_id": "not-a-uuid"}])
def test_bad_query_is_422_and_log_not_asked(use, params):
    fake = use(FakeLog())
    assert client.get(URL, params=params, headers=AUTH).status_code == 422
    assert fake.calls == []


def test_only_known_fields_are_returned(use):
    use(FakeLog(rows=[{**ROW, "secret": "x"}]))
    assert "secret" not in client.get(URL, headers=AUTH).json()["rows"][0]


# ---------- data layer: calls the database function with the caller's token ----------

def test_repository_calls_rpc_with_user_token(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, auth=headers["Authorization"], body=json)
        return httpx.Response(200, json=[ROW])

    monkeypatch.setattr(audit_repository.httpx, "post", fake_post)
    assert SupabaseAuditRepository().read("user-token", 5, None, None) == [ROW]
    assert seen["url"].endswith("/rest/v1/rpc/read_audit_log")
    assert seen["auth"] == "Bearer user-token"
    assert seen["body"] == {"p_limit": 5, "p_before": None, "p_target": None}


@pytest.mark.parametrize("status, error", [(403, AuditLogForbidden), (401, AuditLogForbidden),
                                           (500, AuditLogUnavailable)])
def test_repository_maps_database_answers(monkeypatch, status, error):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(audit_repository.httpx, "post",
                        lambda *a, **k: httpx.Response(status, json={"code": "42501"}))
    with pytest.raises(error):
        SupabaseAuditRepository().read("user-token", 5, None, None)


# ---------- RBAC first (AB#240 + AB#283) ----------

def test_student_is_stopped_by_rbac_before_the_log_is_asked(monkeypatch):
    from app.data import identity_repository, role_repository
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user",
                        lambda self, token: {"id": USER})
    monkeypatch.setattr(role_repository, "fetch_profile_rows",
                        lambda token, user_id: [{"role": "student", "status": "active"}])
    fake = FakeLog()
    app.dependency_overrides[get_audit_repository] = lambda: fake
    try:
        r = client.get(URL, headers=AUTH)
    finally:
        app.dependency_overrides.pop(get_audit_repository, None)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "FORBIDDEN_ROLE"
    assert fake.calls == []                                   # the log was never read


def test_unauthorized_access_rows_are_returned_with_path_and_method(use):
    row = {**ROW, "id": 8, "action": "unauthorized_access", "actor_id": None, "target_user_id": None,
           "actor_role": "anon", "path": "/api/core/profile", "method": "PATCH",
           "changes": {"status": 401, "user_role": "none"}}
    use(FakeLog(rows=[row]))
    got = client.get(URL, headers=AUTH).json()["rows"][0]
    assert got["path"] == "/api/core/profile" and got["method"] == "PATCH" and got["target_user_id"] is None

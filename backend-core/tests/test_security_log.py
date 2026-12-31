"""Tests for the security log: #251 (logger on 401/403), #259 (admin reads it), AB#242 (data layer).
Supabase is replaced by fakes (see conftest.py); nothing here touches the real project."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.security_log_routes import get_security_log_repository
from app.data import identity_repository, role_repository, security_log_repository
from app.data.identity_repository import InvalidSession
from app.data.audit_repository import AuditLogForbidden, AuditLogUnavailable
from app.data.security_log_repository import SecurityLogUnavailable, SupabaseSecurityLogRepository
from app.main import app
from app.services import security_log_service

client = TestClient(app)
ADMIN_URL = "/api/core/admin/ping"
LOG_URL = "/api/core/security-log"
AUTH = {"Authorization": "Bearer user-token-123"}
UID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def signed_in(monkeypatch):
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user",
                        lambda self, token: {"id": UID})


def as_role(monkeypatch, role, status="active"):
    monkeypatch.setattr(role_repository, "fetch_profile_rows",
                        lambda token, user_id: [{"role": role, "status": status}])


# ------------------------------------------------------------------ #251: the logger

def test_missing_token_is_logged_as_anonymous_401(security_log):
    assert client.get(ADMIN_URL).status_code == 401
    assert security_log.writes == [(None, 401, ADMIN_URL, "GET")]


def test_invalid_token_is_logged_without_forwarding_the_token(monkeypatch, security_log):
    def invalid(self, token):
        raise InvalidSession()
    monkeypatch.setattr(identity_repository.SupabaseIdentityRepository, "current_user", invalid)
    assert client.get(ADMIN_URL, headers=AUTH).status_code == 401
    # an invalid token would make Supabase refuse the log call, so the row is anonymous
    assert security_log.writes == [(None, 401, ADMIN_URL, "GET")]


def test_forbidden_role_is_logged_as_403_with_the_users_token(monkeypatch, signed_in, security_log):
    as_role(monkeypatch, "student")
    assert client.get(ADMIN_URL, headers=AUTH).status_code == 403
    assert security_log.writes == [("user-token-123", 403, ADMIN_URL, "GET")]


def test_allowed_request_is_not_logged(monkeypatch, signed_in, security_log):
    as_role(monkeypatch, "admin")
    assert client.get(ADMIN_URL, headers=AUTH).status_code == 200
    assert security_log.writes == []


def test_query_string_with_a_secret_is_never_logged(security_log):
    client.get(ADMIN_URL + "?access_token=TOP-SECRET&password=hunter2")
    assert security_log.writes == [(None, 401, ADMIN_URL, "GET")]
    assert "SECRET" not in repr(security_log.writes) and "hunter2" not in repr(security_log.writes)


def test_method_is_recorded(security_log):
    client.post(ADMIN_URL)  # the route only allows GET -> 405, not a blocked access
    client.get("/api/core/profile")  # 401: needs a login
    assert security_log.writes == [(None, 401, "/api/core/profile", "GET")]


def test_unknown_pages_and_preflight_requests_are_not_logged(security_log):
    assert client.get("/api/core/does-not-exist").status_code == 404
    client.options(ADMIN_URL, headers={"Origin": "http://localhost:3000",
                                       "Access-Control-Request-Method": "GET"})
    assert security_log.writes == []


@pytest.mark.parametrize("error", [SecurityLogUnavailable(), RuntimeError("boom")])
def test_a_failing_log_never_changes_the_answer(security_log, error):
    security_log.error = error
    response = client.get(ADMIN_URL)
    assert response.status_code == 401 and "WWW-Authenticate" in response.headers
    assert response.json() == {"detail": "Missing or malformed Authorization header"}


def test_failed_logins_are_left_to_the_login_lockout():
    for status in (401, 403):
        assert not security_log_service.should_log(status, "/api/core/auth/login", "POST")
        assert not security_log_service.should_log(status, "/api/core/auth/register", "POST")


def test_only_401_and_403_are_logged():
    for status in (200, 201, 404, 422, 500, 503):
        assert not security_log_service.should_log(status, ADMIN_URL, "GET")
    assert security_log_service.should_log(401, ADMIN_URL, "GET")
    assert security_log_service.should_log(403, ADMIN_URL, "GET")


def test_clean_path_drops_query_fragment_control_characters_and_long_tails():
    assert security_log_service.clean_path("/a/b?token=x#frag") == "/a/b"
    assert security_log_service.clean_path("/a\r\nFAKE LINE\x00") == "/aFAKE LINE"
    assert len(security_log_service.clean_path("/" + "a" * 2000)) == security_log_service.MAX_URL_LENGTH
    assert security_log_service.clean_path("") == ""


def test_a_row_dropped_by_the_rate_limit_is_reported_as_not_written(monkeypatch, security_log):
    monkeypatch.setattr(security_log, "write", lambda *a: False)
    assert security_log_service.record_block(401, ADMIN_URL, "GET") is False
    assert client.get(ADMIN_URL).status_code == 401


def test_record_block_returns_false_for_an_empty_path(security_log):
    assert security_log_service.record_block(401, "?only=query", "GET") is False
    assert security_log.writes == []


def test_the_log_is_added_next_to_a_background_task_the_route_already_scheduled(security_log):
    import asyncio
    from starlette.background import BackgroundTask
    from starlette.requests import Request
    from starlette.responses import Response
    from app.api.security_log_middleware import security_log_middleware

    ran = []
    request = Request({"type": "http", "method": "GET", "path": ADMIN_URL, "query_string": b"",
                       "headers": [(b"authorization", b"Bearer abc")]})

    async def call_next(_):
        return Response(status_code=403, background=BackgroundTask(ran.append, "route task"))

    response = asyncio.run(security_log_middleware(request, call_next))
    asyncio.run(response.background())
    assert ran == ["route task"]                                   # the route's own task still runs
    assert security_log.writes == [("abc", 403, ADMIN_URL, "GET")]  # and the block is logged too


# ------------------------------------------------------------------ AB#242: the data layer

class FakeResponse:
    def __init__(self, status=200, body=None, raises=False):
        self.status_code, self._body, self._raises = status, body if body is not None else [], raises
        self.is_success = 200 <= status < 300

    def json(self):
        if self._raises:
            raise ValueError("not json")
        return self._body


@pytest.fixture
def supabase_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://project.example.test")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key-for-tests")


def test_write_calls_the_shared_function_with_the_anon_key_when_there_is_no_user(monkeypatch, supabase_env):
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, headers=headers, json=json)
        return FakeResponse(200, True)
    monkeypatch.setattr(security_log_repository.httpx, "post", fake_post)
    assert SupabaseSecurityLogRepository().write(None, 401, "/x", "GET") is True
    assert seen["url"] == "https://project.example.test/rest/v1/rpc/log_unauthorized_access"
    assert seen["headers"]["apikey"] == seen["headers"]["Authorization"].removeprefix("Bearer ") == "anon-key-for-tests"
    # exactly the parameters of the SQL function; nobody can choose the user, the database does
    assert seen["json"] == {"p_status": 401, "p_path": "/x", "p_method": "GET"}


def test_the_parameters_match_the_sql_function():
    from pathlib import Path
    sql = Path(__file__).parents[2] / "supabase" / "202612230001_audit_log_unauthorized_access.sql"
    if not sql.exists():
        pytest.skip("the supabase folder is not part of the docker image")
    signature = sql.read_text(encoding="utf-8").split("replace function public.log_unauthorized_access(")[1].split(")")[0]
    assert [line.split()[0] for line in signature.strip().splitlines()] == ["p_status", "p_path", "p_method"]


def test_write_with_a_user_token_lets_the_database_read_her_id(monkeypatch, supabase_env):
    seen = {}
    monkeypatch.setattr(security_log_repository.httpx, "post",
                        lambda url, headers, json, timeout: seen.update(headers=headers) or FakeResponse(200, True))
    SupabaseSecurityLogRepository().write("user-jwt", 403, "/x", "GET")
    assert seen["headers"]["Authorization"] == "Bearer user-jwt"
    assert seen["headers"]["apikey"] == "anon-key-for-tests"


def test_write_reports_the_rate_limit(monkeypatch, supabase_env):
    monkeypatch.setattr(security_log_repository.httpx, "post", lambda *a, **k: FakeResponse(200, False))
    assert SupabaseSecurityLogRepository().write(None, 401, "/x", "GET") is False


def test_write_failures_become_unavailable(monkeypatch, supabase_env):
    monkeypatch.setattr(security_log_repository.httpx, "post", lambda *a, **k: FakeResponse(500))
    with pytest.raises(SecurityLogUnavailable):
        SupabaseSecurityLogRepository().write(None, 401, "/x", "GET")

    monkeypatch.setattr(security_log_repository.httpx, "post", lambda *a, **k: FakeResponse(200, raises=True))
    with pytest.raises(SecurityLogUnavailable):
        SupabaseSecurityLogRepository().write(None, 401, "/x", "GET")

    def network_down(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(security_log_repository.httpx, "post", network_down)
    with pytest.raises(SecurityLogUnavailable):
        SupabaseSecurityLogRepository().write(None, 401, "/x", "GET")


def test_write_without_configuration_is_unavailable(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    with pytest.raises(SecurityLogUnavailable):
        SupabaseSecurityLogRepository().write(None, 401, "/x", "GET")


def test_read_page_uses_the_shared_audit_log_function_with_the_admins_token(monkeypatch, supabase_env):
    seen = {}
    monkeypatch.setattr(security_log_repository.httpx, "post",
                        lambda url, headers, json, timeout: seen.update(url=url, headers=headers, json=json)
                        or FakeResponse(200, [{"id": 1}]))
    assert SupabaseSecurityLogRepository().read_page("admin-jwt", 500, 7) == [{"id": 1}]
    assert seen["url"].endswith("/rest/v1/rpc/read_audit_log")
    assert seen["headers"]["Authorization"] == "Bearer admin-jwt"
    assert seen["json"] == {"p_limit": 500, "p_before": 7, "p_target": None}


# ------------------------------------------------------------------ #259: GET /security-log

def blocked(id, status=401, user=None):
    """A row as read_audit_log() returns it for a blocked request (AB#283)."""
    return {"id": id, "created_at": "2026-12-27T10:00:00+00:00", "actor_id": user, "actor_role": "anon",
            "action": "unauthorized_access", "target_user_id": user, "path": ADMIN_URL, "method": "GET",
            "changes": {"status": status, "user_role": "none", "identity_verified": user is not None}}


def profile_change(id):
    return {"id": id, "created_at": "2026-12-27T10:00:00+00:00", "actor_id": UID, "actor_role": "authenticated",
            "action": "profile_update", "target_user_id": UID, "path": None, "method": None,
            "changes": {"mobile": {"old": "1", "new": "2"}}}


class FakeLogReader:
    """Pages like read_audit_log(): newest first, rows with id < before."""
    def __init__(self):
        self.rows, self.error, self.calls = [blocked(9)], None, []

    def read_page(self, token, limit, before):
        self.calls.append((token, limit, before))
        if self.error:
            raise self.error
        rows = sorted(self.rows, key=lambda row: -row["id"])
        return [row for row in rows if before is None or row["id"] < before][:limit]


@pytest.fixture
def reader():
    fake = FakeLogReader()
    app.dependency_overrides[get_security_log_repository] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_security_log_repository, None)


def test_admin_reads_the_log(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin")
    reader.rows = [blocked(9), blocked(8, 403, UID)]
    response = client.get(LOG_URL, headers=AUTH)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    common = {"created_at": "2026-12-27T10:00:00+00:00", "tag": "SECURITY",
              "attempted_url": ADMIN_URL, "http_method": "GET"}
    assert response.json() == {"next_before": None, "rows": [
        {"id": 9, "user_id": None, "status_code": 401, **common},
        {"id": 8, "user_id": UID, "status_code": 403, **common}]}
    assert reader.calls == [("user-token-123", 500, None)]  # her OWN token goes to the database


def test_profile_changes_in_the_shared_log_are_not_shown(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin")
    reader.rows = [profile_change(3), blocked(2), profile_change(1)]
    response = client.get(LOG_URL, headers=AUTH)
    assert [row["id"] for row in response.json()["rows"]] == [2]
    assert "mobile" not in response.text


@pytest.mark.parametrize("code, ids", [(401, [4, 2]), (403, [3, 1])])
def test_filter_by_status_code(monkeypatch, signed_in, reader, code, ids):
    as_role(monkeypatch, "admin")
    reader.rows = [blocked(4), blocked(3, 403, UID), blocked(2), blocked(1, 403, UID)]
    body = client.get(f"{LOG_URL}?status_code={code}", headers=AUTH).json()
    assert [row["id"] for row in body["rows"]] == ids


@pytest.mark.parametrize("role", ["student", "lecturer", "teaching_assistant"])
def test_other_roles_cannot_read_the_log(monkeypatch, signed_in, reader, role):
    as_role(monkeypatch, role)
    assert client.get(LOG_URL, headers=AUTH).status_code == 403
    assert reader.calls == []  # the database was not even asked


def test_a_blocked_admin_cannot_read_the_log(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin", status="blocked")
    assert client.get(LOG_URL, headers=AUTH).status_code == 403
    assert reader.calls == []


def test_reading_without_a_token_is_401_and_is_itself_logged(security_log, reader):
    assert client.get(LOG_URL).status_code == 401
    assert reader.calls == []
    assert security_log.writes == [(None, 401, LOG_URL, "GET")]


def test_paging_walks_over_every_row_once(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin")
    monkeypatch.setattr(security_log_service, "PAGE_SIZE", 3)
    reader.rows = [blocked(n) if n % 2 else profile_change(n) for n in range(1, 12)]
    seen, before = [], None
    for _ in range(10):
        body = client.get(LOG_URL + "?limit=2" + (f"&before={before}" if before else ""), headers=AUTH).json()
        seen += [row["id"] for row in body["rows"]]
        before = body["next_before"]
        if before is None:
            break
    assert before is None and seen == [11, 9, 7, 5, 3, 1]


def test_one_request_reads_a_bounded_number_of_pages(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin")
    monkeypatch.setattr(security_log_service, "PAGE_SIZE", 2)
    reader.rows = [profile_change(n) for n in range(2, 60)] + [blocked(1)]
    body = client.get(LOG_URL, headers=AUTH).json()
    assert len(reader.calls) == security_log_service.MAX_PAGES
    assert body == {"rows": [], "next_before": 40}  # nothing found yet, but the search can go on


@pytest.mark.parametrize("query", ["limit=0", "limit=501", "before=0", "limit=abc", "status_code=200"])
def test_bad_query_values_are_422(monkeypatch, signed_in, reader, query):
    as_role(monkeypatch, "admin")
    assert client.get(f"{LOG_URL}?{query}", headers=AUTH).status_code == 422


def test_the_database_can_still_refuse(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin")
    reader.error = AuditLogForbidden()
    assert client.get(LOG_URL, headers=AUTH).status_code == 403


def test_unavailable_log_is_503(monkeypatch, signed_in, reader):
    as_role(monkeypatch, "admin")
    reader.error = AuditLogUnavailable()
    assert client.get(LOG_URL, headers=AUTH).status_code == 503

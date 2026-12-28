"""AB#279: only an active admin reads the log of grade saves."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

URL = "/api/courses/audit-logs"
ADMIN_ID = "11111111-1111-1111-1111-111111111111"
AUTH = {"Authorization": "Bearer admin-token"}
ROW = {
    "id": 7, "submission_id": "s1", "assignment_id": "a1", "student_id": "student-1",
    "actor_user_id": "22222222-2222-2222-2222-222222222222", "action": "grade_change",
    "previous_grade": 70, "new_grade": 85, "previous_feedback": "ok", "new_feedback": "good",
    "created_at": "2026-12-27T18:00:00+00:00",
}

client = TestClient(app)


class FakeSupabase:
    """Stands in for Supabase at the HTTP level, so all three layers really run."""

    def __init__(self):
        self.user = httpx.Response(200, json={"id": ADMIN_ID})
        self.profiles = httpx.Response(200, json=[{"role": "admin", "status": "active"}])
        self.logs = httpx.Response(200, json=[ROW])
        self.requests = []

    def get(self, url, headers=None, params=None, timeout=None):
        request = httpx.Request("GET", url, headers=headers, params=params)
        self.requests.append(request)
        answer = {
            "/auth/v1/user": self.user,
            "/rest/v1/profiles": self.profiles,
            "/rest/v1/grade_audit_logs": self.logs,
        }[request.url.path]
        if isinstance(answer, Exception):
            raise answer
        answer.request = request
        return answer

    @property
    def log_requests(self):
        return [r for r in self.requests if r.url.path.endswith("/grade_audit_logs")]


@pytest.fixture
def supabase(monkeypatch):
    fake = FakeSupabase()
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(httpx, "get", fake.get)
    return fake


def test_admin_reads_the_log_with_her_own_token(supabase):
    response = client.get(URL, headers=AUTH)

    assert response.status_code == 200
    assert response.json() == {"rows": [ROW], "next_before": None}
    request = supabase.log_requests[0]
    assert request.headers["Authorization"] == "Bearer admin-token"
    assert dict(request.url.params) == {"select": "*", "order": "id.desc", "limit": "100"}


def test_filters_by_submission_dates_and_page(supabase):
    response = client.get(URL, headers=AUTH, params={
        "submission_id": "s1",
        "date_from": "2026-12-27T00:00:00+02:00",
        "date_to": "2026-12-28T00:00:00+02:00",
        "before": 50,
        "limit": 1,
    })

    assert response.json()["next_before"] == 7
    params = supabase.log_requests[0].url.params
    assert params["submission_id"] == "eq.s1"
    assert params["id"] == "lt.50"
    assert params["limit"] == "1"
    assert params.get_list("created_at") == [
        "gte.2026-12-27T00:00:00+02:00", "lt.2026-12-28T00:00:00+02:00",
    ]


@pytest.mark.parametrize("header", [None, "Basic abc", "Bearer ", "Bearer two words"])
def test_missing_or_malformed_token_is_401(supabase, header):
    response = client.get(URL, headers={"Authorization": header} if header else {})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert supabase.requests == []


def test_token_refused_by_supabase_is_401(supabase):
    supabase.user = httpx.Response(401, json={})

    assert client.get(URL, headers=AUTH).status_code == 401
    assert supabase.log_requests == []


@pytest.mark.parametrize("profiles", [
    [{"role": "student", "status": "active"}],
    [{"role": "lecturer", "status": "active"}],
    [{"role": "teaching_assistant", "status": "active"}],
    [{"role": "admin", "status": "blocked"}],
    [],
])
def test_anyone_but_an_active_admin_is_403(supabase, profiles):
    supabase.profiles = httpx.Response(200, json=profiles)

    assert client.get(URL, headers=AUTH).status_code == 403
    assert supabase.log_requests == []


@pytest.mark.parametrize("broken", ["user", "profiles"])
@pytest.mark.parametrize("answer", [httpx.ConnectError("secret-host"), httpx.Response(500, text="secret")])
def test_role_that_cannot_be_checked_is_503(supabase, broken, answer):
    setattr(supabase, broken, answer)

    response = client.get(URL, headers=AUTH)

    assert response.status_code == 503
    assert "secret" not in response.text
    assert supabase.log_requests == []


def test_supabase_not_configured_is_503(supabase, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")

    assert client.get(URL, headers=AUTH).status_code == 503


@pytest.mark.parametrize("answer", [
    httpx.ConnectError("secret-host"),
    httpx.Response(404, json={"message": "secret table"}),
    httpx.Response(200, text="not json"),
])
def test_log_that_cannot_be_read_is_502_without_internal_details(supabase, answer):
    supabase.logs = answer

    response = client.get(URL, headers=AUTH)

    assert response.status_code == 502
    assert response.json() == {"detail": "The grade log could not be read"}


@pytest.mark.parametrize("params", [
    {"limit": 0},
    {"limit": 501},
    {"before": 0},
    {"before": 2**63},
    {"submission_id": ""},
    {"date_from": "yesterday"},
    {"date_from": "2026-12-27T00:00:00"},  # no time zone
    {"date_from": "2026-12-28T00:00:00Z", "date_to": "2026-12-27T00:00:00Z"},
])
def test_invalid_filters_are_422(supabase, params):
    assert client.get(URL, headers=AUTH, params=params).status_code == 422
    assert supabase.log_requests == []


def test_the_log_cannot_be_changed_through_the_api(supabase):
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert client.request(method, URL, headers=AUTH).status_code == 405

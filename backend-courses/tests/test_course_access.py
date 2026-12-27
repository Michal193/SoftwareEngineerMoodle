"""AB#262, AB#277: who may read and change course content. Supabase is replaced at the HTTP level."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

LECTURER = "11111111-1111-4111-8111-111111111111"
ASSISTANT = "22222222-2222-4222-8222-222222222222"
STUDENT = "33333333-3333-4333-8333-333333333333"
ADMIN = "44444444-4444-4444-8444-444444444444"
BLOCKED = "55555555-5555-4555-8555-555555555555"

# token -> (user id, role, status, {course: role in the course})
USERS = {
    "lecturer": (LECTURER, "lecturer", "active", {"course-1": "lecturer"}),
    "assistant": (ASSISTANT, "teaching_assistant", "active", {"course-1": "teaching_assistant"}),
    "student": (STUDENT, "student", "active", {"course-1": "student"}),
    "admin": (ADMIN, "admin", "active", {}),
    "blocked": (BLOCKED, "lecturer", "blocked", {}),
}
TOPIC = {"id": "t1", "course_id": "course-1", "title": "מבוא", "created_at": "2026-12-01T10:00:00Z"}
ASSIGNMENT = {"id": "a1", "course_id": "course-1", "topic_id": None, "title": "מטלה 1",
              "instructions": "לפתור", "due_date": "2027-01-10T10:00:00Z", "created_by": LECTURER,
              "created_at": "2026-12-01T10:00:00Z"}
NEW_ASSIGNMENT = {"title": "מטלה", "instructions": "לפתור", "due_date": "2027-01-10T10:00:00Z"}


@pytest.fixture
def supabase(monkeypatch):
    """A small fake of the Supabase REST API. Returns the list of calls it received."""
    app.dependency_overrides.clear()
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    calls = []

    def answer(method, url, headers, params=None, json=None, **_):
        request = httpx.Request(method, url, params=params)
        path, query = request.url.path, dict(request.url.params)
        token = headers["Authorization"].removeprefix("Bearer ")
        calls.append((method, path, token))
        user = USERS.get(token)
        if path == "/auth/v1/user":
            return httpx.Response(200 if user else 401, json={"id": user[0]} if user else {}, request=request)
        user_id, role, status, courses = user
        rows = [TOPIC]
        if path.endswith("/profiles"):
            rows = [{"role": role, "status": status}]
        elif path.endswith("/course_memberships"):
            assert query["user_id"] == f"eq.{user_id}"
            wanted = query.get("role", "").removeprefix("eq.").removeprefix("in.").strip("()")
            course = query["course_id"].removeprefix("eq.")
            mine = courses.get(course)
            rows = [{"course_id": course}] if mine and (not wanted or mine in wanted.split(",")) else []
        elif path.endswith("/course_catalog"):
            assert query["course_memberships.user_id"] == f"eq.{user_id}"
            rows = [{"id": c, "title": "מבוא", "course_memberships": [{"role": r}]}
                    for c, r in courses.items()]
        elif path.endswith("/assignments"):
            rows = [{**ASSIGNMENT, **(json or {})}]
        elif method == "POST":
            rows = [{**TOPIC, **json}]
        elif query.get("id") == "eq.other-course-topic":
            rows = []
        return httpx.Response(200, json=rows, request=request)

    monkeypatch.setattr(httpx, "get", lambda url, **kw: answer("GET", url, **kw))
    monkeypatch.setattr(httpx, "post", lambda url, **kw: answer("POST", url, **kw))
    return calls


def call(method, path, token=None, **kwargs):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return TestClient(app).request(method, f"/api/courses{path}", headers=headers, **kwargs)


@pytest.mark.parametrize("token,course,expected", [
    ("lecturer", "course-1", 201),
    ("assistant", "course-1", 201),
    ("lecturer", "course-2", 403),  # a lecturer, but not of this course
    ("student", "course-1", 403),
    ("admin", "course-1", 403),
    ("blocked", "course-1", 403),
    ("expired", "course-1", 401),
    (None, "course-1", 401),
])
def test_only_active_course_staff_can_create_a_topic(supabase, token, course, expected):
    response = call("POST", f"/{course}/topics", token, json={"title": "נושא חדש"})
    assert response.status_code == expected
    writes = [c for c in supabase if c[:2] == ("POST", "/rest/v1/topics")]
    # The write uses the lecturer's own token, so the database checks her permission too.
    assert writes == ([("POST", "/rest/v1/topics", token)] if expected == 201 else [])


@pytest.mark.parametrize("resource", ["topics", "materials", "assignments"])
@pytest.mark.parametrize("token,course,expected", [
    ("lecturer", "course-1", 200),
    ("student", "course-1", 200),
    ("student", "course-2", 403),
    ("admin", "course-1", 403),
    ("expired", "course-1", 401),
    (None, "course-1", 401),
])
def test_only_course_members_can_read_content(supabase, monkeypatch, resource, token, course, expected):
    monkeypatch.setitem(TOPIC, "topic_id", None)
    monkeypatch.setitem(TOPIC, "file_name", "a.pdf")
    monkeypatch.setitem(TOPIC, "file_url", "")
    assert call("GET", f"/{course}/{resource}", token).status_code == expected
    reads = [c for c in supabase if c[1] == f"/rest/v1/{resource}"]
    assert reads == ([("GET", f"/rest/v1/{resource}", token)] if expected == 200 else [])


@pytest.mark.parametrize("token,expected", [
    ("lecturer", [{"id": "course-1", "title": "מבוא", "role": "lecturer"}]),
    ("student", [{"id": "course-1", "title": "מבוא", "role": "student"}]),
    ("admin", []),
])
def test_my_courses_include_the_role_in_each_course(supabase, token, expected):
    response = call("GET", "/mine", token)
    assert response.status_code == 200
    assert response.json() == expected


def test_my_courses_require_login(supabase):
    assert call("GET", "/mine").status_code == 401


@pytest.mark.parametrize("path", ["/mine", "/course-1/topics", "/course-1/materials", "/course-1/assignments"])
def test_an_unreachable_supabase_never_opens_access(supabase, monkeypatch, path):
    def fail(url, **_):
        raise httpx.ConnectError("down", request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", fail)
    assert call("GET", path, "lecturer").status_code == 503


@pytest.mark.parametrize("token,course,expected", [
    ("lecturer", "course-1", 201),
    ("assistant", "course-1", 201),
    ("lecturer", "course-2", 403),
    ("student", "course-1", 403),
    ("admin", "course-1", 403),
    ("blocked", "course-1", 403),
    ("expired", "course-1", 401),
    (None, "course-1", 401),
])
def test_only_active_course_staff_can_publish_an_assignment(supabase, token, course, expected):
    response = call("POST", f"/{course}/assignments", token, json=NEW_ASSIGNMENT)
    assert response.status_code == expected
    writes = [c for c in supabase if c[:2] == ("POST", "/rest/v1/assignments")]
    assert writes == ([("POST", "/rest/v1/assignments", token)] if expected == 201 else [])
    if expected == 201:
        assert response.json()["created_by"] == USERS[token][0]


def test_an_assignment_cannot_use_a_topic_of_another_course(supabase):
    response = call("POST", "/course-1/assignments", "lecturer",
                    json={**NEW_ASSIGNMENT, "topic_id": "other-course-topic"})
    assert response.status_code == 404
    assert ("POST", "/rest/v1/assignments", "lecturer") not in supabase


def test_publishing_fails_closed_when_supabase_is_unreachable(supabase, monkeypatch):
    def fail(url, **_):
        raise httpx.ConnectError("down", request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", fail)
    assert call("POST", "/course-1/assignments", "lecturer", json=NEW_ASSIGNMENT).status_code == 503
    assert supabase == []


def test_listing_assignments_reports_a_supabase_failure(supabase, monkeypatch):
    get = httpx.get

    def fail(url, **kwargs):
        if url.endswith("/assignments"):
            return httpx.Response(500, request=httpx.Request("GET", url))
        return get(url, **kwargs)
    monkeypatch.setattr(httpx, "get", fail)
    assert call("GET", "/course-1/assignments", "student").status_code == 502


def test_listing_assignments_without_configuration_returns_503(supabase, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")
    assert call("GET", "/course-1/assignments", "student").status_code == 503

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.routes import router
from app.data import supabase_client
from app.data.supabase_client import UnauthorizedUser

app = FastAPI()
app.include_router(router, prefix="/api/analytics")
client = TestClient(app)

LECTURER_ID = "33333333-3333-3333-3333-333333333333"
TOKEN = "course-access-token"
COURSE_ID = "course-1"
CORE_URL = "http://core.test"
COURSES_URL = "http://courses.test"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def auth_as_user(monkeypatch):
    def fake_get_user(token: str):
        if token != TOKEN:
            raise UnauthorizedUser("Invalid token")
        return {"id": LECTURER_ID}

    monkeypatch.setattr(supabase_client, "get_user_from_token", fake_get_user)
    monkeypatch.setenv("CORE_SERVICE_URL", CORE_URL)
    monkeypatch.setenv("COURSES_SERVICE_URL", COURSES_URL)


@pytest.mark.parametrize(
    ("core_status", "role", "courses", "expected_status"),
    [
        (
            200,
            "lecturer",
            [{"id": COURSE_ID, "title": "Course 1", "role": "lecturer"}],
            200,
        ),
        (
            200,
            "lecturer",
            [{"id": "course-2", "title": "Course 2", "role": "lecturer"}],
            403,
        ),
        (
            200,
            "lecturer",
            [{"id": COURSE_ID, "title": "Course 1", "role": "student"}],
            403,
        ),
        (
            200,
            "student",
            [{"id": COURSE_ID, "title": "Course 1", "role": "student"}],
            403,
        ),
        (
            200,
            "teaching_assistant",
            [{"id": COURSE_ID, "title": "Course 1", "role": "teaching_assistant"}],
            403,
        ),
        (403, None, [], 403),
    ],
)
def test_engagement_requires_active_lecturer_membership(
    auth_as_user,
    monkeypatch,
    core_status,
    role,
    courses,
    expected_status,
):
    service_calls = []
    activity_reads = []

    def fake_get(url, headers, timeout):
        service_calls.append((url, headers, timeout))
        assert headers == {"Authorization": f"Bearer {TOKEN}"}
        if url == f"{CORE_URL}/api/core/me/role":
            body = {"role": role} if role is not None else {"detail": "Forbidden"}
            return httpx.Response(
                core_status,
                json=body,
                request=httpx.Request("GET", url),
            )
        if url == f"{COURSES_URL}/api/courses/mine":
            return httpx.Response(
                200,
                json=courses,
                request=httpx.Request("GET", url),
            )
        pytest.fail(f"Unexpected service request: {url}")

    def fake_select(table, query="select=*", user_token=None):
        activity_reads.append((table, query, user_token))
        assert table == "student_activity_logs"
        assert user_token == TOKEN
        return []

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = client.get(
        f"/api/analytics/courses/{COURSE_ID}/engagement",
        headers=HEADERS,
    )

    assert response.status_code == expected_status
    expected_service_calls = [(f"{CORE_URL}/api/core/me/role", HEADERS, 5)]
    if core_status == 200 and role == "lecturer":
        expected_service_calls.append((f"{COURSES_URL}/api/courses/mine", HEADERS, 5))
    assert service_calls == expected_service_calls

    if expected_status == 200:
        assert response.json() == {"course_id": COURSE_ID, "materials": []}
        assert len(activity_reads) == 1
    else:
        assert activity_reads == []


@pytest.mark.parametrize(
    ("failure_kind", "expected_calls"),
    [
        ("core_unreachable", 1),
        ("courses_unavailable", 2),
        ("courses_url_missing", 1),
        ("courses_url_invalid", 1),
    ],
)
def test_engagement_fails_closed_when_authorization_service_is_unavailable(
    auth_as_user,
    monkeypatch,
    failure_kind,
    expected_calls,
):
    calls = []
    activity_reads = []

    if failure_kind == "courses_url_missing":
        monkeypatch.delenv("COURSES_SERVICE_URL")
    elif failure_kind == "courses_url_invalid":
        monkeypatch.setenv("COURSES_SERVICE_URL", "http://courses.test:invalid")

    def fake_get(url, headers, timeout):
        calls.append(url)
        if failure_kind == "core_unreachable":
            raise httpx.ConnectError(
                "Core is unavailable",
                request=httpx.Request("GET", url),
            )
        if url == f"{CORE_URL}/api/core/me/role":
            return httpx.Response(
                200,
                json={"role": "lecturer"},
                request=httpx.Request("GET", url),
            )
        if failure_kind == "courses_unavailable":
            return httpx.Response(
                502,
                json={"detail": "Courses could not reach Supabase"},
                request=httpx.Request("GET", url),
            )
        pytest.fail(f"Unexpected service request: {url}")

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda *args, **kwargs: activity_reads.append((args, kwargs)) or [],
    )

    response = client.get(
        f"/api/analytics/courses/{COURSE_ID}/engagement",
        headers=HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Course authorization verification unavailable"
    }
    assert len(calls) == expected_calls
    assert activity_reads == []

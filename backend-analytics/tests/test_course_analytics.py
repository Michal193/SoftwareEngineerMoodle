from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api import routes
from app.data import course_analytics_repo, supabase_client
from app.data.supabase_client import UnauthorizedUser
from app.services import analytics_service


app = FastAPI()
app.include_router(routes.router, prefix="/api/analytics")
client = TestClient(app)

LECTURER_ID = "33333333-3333-3333-3333-333333333333"
LECTURER_HEADERS = {"Authorization": "Bearer lecturer-token"}


@pytest.fixture
def auth_as_lecturer(monkeypatch):
    def fake_get_user(token: str):
        if token == "lecturer-token":
            return {"id": LECTURER_ID}
        raise UnauthorizedUser("Invalid token")

    monkeypatch.setattr(supabase_client, "get_user_from_token", fake_get_user)


@pytest.fixture
def authorized_course_analytics():
    app.dependency_overrides[routes.require_lecturer_course_access] = (
        lambda course_id: routes.AuthenticatedUser(
            user_id=LECTURER_ID,
            token="lecturer-token",
        )
    )
    yield
    app.dependency_overrides.pop(routes.require_lecturer_course_access, None)


def _set_course_data(monkeypatch, grades, assignments, enrolled, submitted):
    monkeypatch.setattr(
        course_analytics_repo,
        "get_course_grades",
        lambda course_id, user_token=None: grades,
    )
    monkeypatch.setattr(
        course_analytics_repo,
        "get_course_assignment_count",
        lambda course_id, user_token=None: assignments,
    )
    monkeypatch.setattr(
        course_analytics_repo,
        "get_enrollment_submission_counts",
        lambda course_id, user_token=None: (enrolled, submitted),
    )


def test_unauthenticated_course_analytics_does_not_read_data(monkeypatch):
    monkeypatch.setattr(
        analytics_service,
        "get_course_analytics",
        lambda *args, **kwargs: pytest.fail("must not retrieve analytics without authentication"),
    )

    response = client.get("/api/analytics/courses/course-1/analytics")

    assert response.status_code == 401


def test_course_analytics_fails_closed_when_authorization_is_unavailable(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(
        analytics_service,
        "get_course_analytics",
        lambda *args, **kwargs: pytest.fail("must not retrieve analytics without authorization"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/analytics",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Course authorization verification unavailable"}


def test_course_analytics_rejects_lecturer_without_course_access(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(routes, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        analytics_service,
        "get_course_analytics",
        lambda *args, **kwargs: pytest.fail("must not retrieve analytics for an unauthorized course"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/analytics",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 403


def test_course_analytics_returns_average_even_median_and_submission_rate(
    authorized_course_analytics,
    monkeypatch,
):
    _set_course_data(
        monkeypatch,
        grades=[70, 80, 90, 90],
        assignments=2,
        enrolled=4,
        submitted=6,
    )

    response = client.get("/api/analytics/courses/course-1/analytics")

    assert response.status_code == 200
    assert response.json() == {
        "course_id": "course-1",
        "average_grade": 82.5,
        "median_grade": 85.0,
        "submission_rate": 75.0,
        "graded_count": 4,
        "assignments_count": 2,
        "submitted_count": 6,
        "enrolled_count": 4,
    }


def test_course_analytics_calculates_odd_median_and_rate(
    authorized_course_analytics,
    monkeypatch,
):
    _set_course_data(
        monkeypatch,
        grades=[60, 70, 80],
        assignments=2,
        enrolled=3,
        submitted=5,
    )

    response = client.get("/api/analytics/courses/course-1/analytics")

    assert response.status_code == 200
    assert response.json()["average_grade"] == 70.0
    assert response.json()["median_grade"] == 70.0
    assert response.json()["submission_rate"] == pytest.approx(83.3333333333)


def test_empty_course_has_empty_grade_metrics_and_zero_submission_rate(
    authorized_course_analytics,
    monkeypatch,
):
    _set_course_data(
        monkeypatch,
        grades=[],
        assignments=0,
        enrolled=None,
        submitted=None,
    )

    response = client.get("/api/analytics/courses/course-1/analytics")

    assert response.status_code == 200
    assert response.json() == {
        "course_id": "course-1",
        "average_grade": None,
        "median_grade": None,
        "submission_rate": 0.0,
        "graded_count": 0,
        "assignments_count": 0,
        "submitted_count": None,
        "enrolled_count": None,
    }


def test_course_with_assignments_but_no_grades_keeps_grade_metrics_empty(
    authorized_course_analytics,
    monkeypatch,
):
    _set_course_data(
        monkeypatch,
        grades=[],
        assignments=3,
        enrolled=2,
        submitted=4,
    )

    response = client.get("/api/analytics/courses/course-1/analytics")

    assert response.status_code == 200
    assert response.json()["average_grade"] is None
    assert response.json()["median_grade"] is None
    assert response.json()["graded_count"] == 0
    assert response.json()["submission_rate"] == pytest.approx(66.6666666667)


def test_submission_rate_is_unavailable_without_enrollment_counts(
    authorized_course_analytics,
    monkeypatch,
):
    _set_course_data(
        monkeypatch,
        grades=[95],
        assignments=1,
        enrolled=None,
        submitted=None,
    )

    response = client.get("/api/analytics/courses/course-1/analytics")

    assert response.status_code == 200
    assert response.json()["submission_rate"] is None
    assert response.json()["submitted_count"] is None
    assert response.json()["enrolled_count"] is None


def test_course_analytics_data_adapter_queries_course_tables(monkeypatch):
    calls = []

    def fake_select(table, query, user_token=None):
        calls.append((table, query, user_token))
        if table == "grades":
            return [{"score": 87.5}]
        return [{"id": "assignment-1"}]

    monkeypatch.setattr(supabase_client, "select", fake_select)

    grades = course_analytics_repo.get_course_grades(
        "CS 101&status=eq.completed",
        user_token="lecturer-token",
    )
    assignment_count = course_analytics_repo.get_course_assignment_count(
        "CS 101&status=eq.completed",
        user_token="lecturer-token",
    )

    assert grades == [87.5]
    assert assignment_count == 1
    assert calls == [
        (
            "grades",
            "select=score&course_id=eq.CS%20101%26status%3Deq.completed",
            "lecturer-token",
        ),
        (
            "assignments",
            "select=id&course_id=eq.CS%20101%26status%3Deq.completed",
            "lecturer-token",
        ),
    ]

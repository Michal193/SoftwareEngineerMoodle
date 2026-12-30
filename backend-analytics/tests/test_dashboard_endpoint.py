import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.data.supabase_client import SupabaseNotConfigured
from app.main import app
from app.services import analytics_service

client = TestClient(app)


class _DummyTask:
    def __init__(self, status):
        self.status = status


def _override_user(user_id="student-1", token="tok"):
    app.dependency_overrides[routes.get_current_user] = lambda: routes.AuthenticatedUser(
        user_id=user_id,
        token=token,
    )


def test_get_course_dashboard_happy_path(monkeypatch):
    _override_user()
    monkeypatch.setattr(routes, "verify_student_course_enrollment", lambda *a, **kw: True)
    monkeypatch.setattr(
        analytics_service,
        "list_tasks",
        lambda **kwargs: [
            _DummyTask("pending"),
            _DummyTask("completed"),
            _DummyTask("completed"),
        ],
    )

    try:
        res = client.get(
            "/api/analytics/courses/course-1/dashboard",
            headers={"Authorization": "Bearer tok"},
        )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    body = res.json()
    assert body["course_id"] == "course-1"
    assert body["analytics"] is None
    assert body["open_tasks_count"] == 1
    assert body["completed_tasks_count"] == 2
    assert "enrolled_count" not in body
    assert "submitted_count" not in body


def test_get_course_dashboard_requires_auth():
    app.dependency_overrides.clear()
    res = client.get("/api/analytics/courses/course-1/dashboard")
    assert res.status_code == 401


def test_get_course_dashboard_forbidden_when_not_enrolled(monkeypatch):
    _override_user()
    monkeypatch.setattr(routes, "verify_student_course_enrollment", lambda *a, **kw: False)

    try:
        res = client.get(
            "/api/analytics/courses/course-1/dashboard",
            headers={"Authorization": "Bearer tok"},
        )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 403


def test_get_course_dashboard_503_when_enrollment_check_unavailable():
    _override_user()

    try:
        res = client.get(
            "/api/analytics/courses/course-1/dashboard",
            headers={"Authorization": "Bearer tok"},
        )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 503


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (SupabaseNotConfigured("down"), 503),
        (httpx.HTTPError("boom"), 502),
    ],
)
def test_get_course_dashboard_supabase_errors(monkeypatch, exc, expected_status):
    _override_user()
    monkeypatch.setattr(routes, "verify_student_course_enrollment", lambda *a, **kw: True)

    def _raise(**kwargs):
        raise exc

    monkeypatch.setattr(analytics_service, "list_tasks", _raise)

    try:
        res = client.get(
            "/api/analytics/courses/course-1/dashboard",
            headers={"Authorization": "Bearer tok"},
        )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == expected_status

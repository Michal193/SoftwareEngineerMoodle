from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api import routes
from app.data import activity_repo, supabase_client
from app.data.supabase_client import UnauthorizedUser
from app.services import activity_service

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


def test_engagement_metrics_deduplicate_viewers_and_average_dwell_time(monkeypatch):
    rows = [
        {
            "material_id": "material-1",
            "material_title": "Lecture slides",
            "student_id": "student-1",
            "activity_type": "material_view",
            "metadata": {"duration_seconds": 60},
        },
        {
            "material_id": "material-1",
            "material_title": "Lecture slides",
            "student_id": "student-1",
            "activity_type": "material_view",
            "metadata": {"dwell_seconds": 30},
        },
        {
            "material_id": "material-1",
            "student_id": "student-2",
            "activity_type": "material_view",
            "metadata": {},
        },
        {
            "material_id": "material-1",
            "student_id": "student-3",
            "activity_type": "material_click",
            "metadata": {"duration_seconds": 300},
        },
        {
            "material_id": "material-2",
            "student_id": "student-1",
            "activity_type": "material_download",
            "metadata": None,
        },
    ]
    captured = {}

    def fake_list_course_activity(course_id, user_token=None):
        captured["course_id"] = course_id
        captured["user_token"] = user_token
        return rows

    monkeypatch.setattr(activity_repo, "list_course_activity", fake_list_course_activity)

    summary = activity_service.get_material_engagement_metrics(
        "course-1",
        user_token="lecturer-token",
    )

    assert captured == {"course_id": "course-1", "user_token": "lecturer-token"}
    assert summary.course_id == "course-1"
    assert summary.materials[0].model_dump() == {
        "material_id": "material-1",
        "material_title": "Lecture slides",
        "unique_viewers": 2,
        "total_views": 3,
        "average_dwell_seconds": 30.0,
    }
    assert summary.materials[1].model_dump() == {
        "material_id": "material-2",
        "material_title": None,
        "unique_viewers": 0,
        "total_views": 0,
        "average_dwell_seconds": 0.0,
    }


def test_missing_dwell_metadata_defaults_to_zero(monkeypatch):
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: [
            {
                "material_id": "material-1",
                "student_id": "student-1",
                "activity_type": "material_view",
                "metadata": {"duration_seconds": 20},
            },
            {
                "material_id": "material-1",
                "student_id": "student-2",
                "activity_type": "material_view",
                "metadata": None,
            },
        ],
    )

    summary = activity_service.get_material_engagement_metrics("course-1")

    assert summary.materials[0].average_dwell_seconds == 10.0


def test_empty_activity_returns_empty_material_metrics(monkeypatch):
    monkeypatch.setattr(activity_repo, "list_course_activity", lambda *_args, **_kwargs: [])

    summary = activity_service.get_material_engagement_metrics("course-1")

    assert summary.model_dump() == {"course_id": "course-1", "materials": []}


def test_engagement_endpoint_fails_closed_when_authorization_is_unavailable(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: pytest.fail("must not read activity without verified course access"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Course authorization verification unavailable"
    }


def test_engagement_endpoint_rejects_lecturer_without_course_access(
    auth_as_lecturer,
    monkeypatch,
):
    monkeypatch.setattr(routes, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda *_args, **_kwargs: pytest.fail("must not read activity for an unauthorized course"),
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 403


def test_engagement_endpoint_returns_summary_after_access_is_verified(
    auth_as_lecturer,
    monkeypatch,
):
    access_checks = []
    activity_calls = []
    monkeypatch.setattr(
        routes,
        "verify_lecturer_course_access",
        lambda user_id, course_id, token: access_checks.append(
            (user_id, course_id, token)
        )
        or True,
    )
    monkeypatch.setattr(
        activity_repo,
        "list_course_activity",
        lambda course_id, user_token=None: activity_calls.append(
            (course_id, user_token)
        )
        or [
            {
                "material_id": "material-1",
                "student_id": "student-1",
                "activity_type": "material_view",
                "metadata": {"dwell_seconds": 45},
            }
        ],
    )

    response = client.get(
        "/api/analytics/courses/course-1/engagement",
        headers=LECTURER_HEADERS,
    )

    assert response.status_code == 200
    assert response.json() == {
        "course_id": "course-1",
        "materials": [
            {
                "material_id": "material-1",
                "material_title": None,
                "unique_viewers": 1,
                "total_views": 1,
                "average_dwell_seconds": 45.0,
            }
        ],
    }
    assert access_checks == [(LECTURER_ID, "course-1", "lecturer-token")]
    assert activity_calls == [("course-1", "lecturer-token")]


def test_activity_repository_queries_only_the_requested_course(monkeypatch):
    calls = []

    def fake_select(table, query, user_token=None):
        calls.append((table, query, user_token))
        return []

    monkeypatch.setattr(supabase_client, "select", fake_select)

    assert activity_repo.list_course_activity(
        "CS 101&status=eq.completed",
        user_token="lecturer-token",
    ) == []
    assert calls == [
        (
            "student_activity_logs",
            "select=student_id,material_id,activity_type,metadata&course_id=eq.CS%20101%26status%3Deq.completed",
            "lecturer-token",
        )
    ]

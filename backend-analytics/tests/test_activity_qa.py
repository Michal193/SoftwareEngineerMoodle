from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api import routes
from app.data import supabase_client
from app.data.activity_repo import ACTIVITY_LOGS_TABLE
from app.data.supabase_client import UnauthorizedUser

app = FastAPI()
app.include_router(routes.router, prefix="/api/analytics")
client = TestClient(app)

STUDENT_ID = "11111111-1111-1111-1111-111111111111"
OTHER_STUDENT_ID = "22222222-2222-2222-2222-222222222222"
TOKEN = "activity-qa-token"
ACTIVITY_TYPES = (
    "course_view",
    "material_view",
    "material_click",
    "material_download",
)


@pytest.fixture
def authenticated_student(monkeypatch):
    def fake_get_user(token: str):
        if token == TOKEN:
            return {"id": STUDENT_ID}
        raise UnauthorizedUser("Invalid token")

    monkeypatch.setattr(supabase_client, "get_user_from_token", fake_get_user)
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def enrolled_student(monkeypatch):
    monkeypatch.setattr(
        routes,
        "verify_student_course_enrollment",
        lambda student_id, course_id, user_token: True,
    )


@pytest.fixture
def activity_storage(monkeypatch):
    writes = []

    def fake_insert(table, row, user_token=None):
        writes.append((table, row, user_token))
        return [
            {
                "id": len(writes),
                **row,
                "created_at": datetime(2026, 12, 27, tzinfo=timezone.utc).isoformat(),
            }
        ]

    monkeypatch.setattr(supabase_client, "insert", fake_insert)
    return writes


@pytest.mark.parametrize("activity_type", ACTIVITY_TYPES)
def test_activity_qa_records_authenticated_events_end_to_end(
    authenticated_student,
    enrolled_student,
    activity_storage,
    activity_type,
):
    metadata = {
        "source": "activity-qa",
        "duration_seconds": 42,
        "dwell_seconds": 30,
    }

    response = client.post(
        "/api/analytics/activity",
        headers=authenticated_student,
        json={
            "course_id": "  course-qa  ",
            "material_id": f"material-{activity_type}",
            "activity_type": activity_type,
            "metadata": metadata,
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": 1,
        "student_id": STUDENT_ID,
        "course_id": "course-qa",
        "material_id": f"material-{activity_type}",
        "activity_type": activity_type,
        "metadata": metadata,
        "created_at": "2026-12-27T00:00:00Z",
    }
    assert activity_storage == [
        (
            ACTIVITY_LOGS_TABLE,
            {
                "student_id": STUDENT_ID,
                "course_id": "course-qa",
                "material_id": f"material-{activity_type}",
                "activity_type": activity_type,
                "metadata": metadata,
            },
            TOKEN,
        )
    ]


@pytest.mark.parametrize(
    "payload",
    [
        {"course_id": "course-qa", "activity_type": "unknown_event"},
        {"course_id": "course-qa", "activity_type": ""},
        {"course_id": "   ", "activity_type": "course_view"},
    ],
)
def test_activity_qa_rejects_invalid_event_and_course_without_writing(
    authenticated_student,
    activity_storage,
    payload,
):
    response = client.post(
        "/api/analytics/activity",
        headers=authenticated_student,
        json=payload,
    )

    assert response.status_code == 422
    assert activity_storage == []


@pytest.mark.parametrize(
    "identity_override",
    [
        {"student_id": OTHER_STUDENT_ID},
        {"metadata": {"student_id": OTHER_STUDENT_ID}},
    ],
)
def test_activity_qa_rejects_spoofed_student_identity(
    authenticated_student,
    enrolled_student,
    activity_storage,
    identity_override,
):
    response = client.post(
        "/api/analytics/activity",
        headers=authenticated_student,
        json={
            "course_id": "course-qa",
            "activity_type": "material_view",
            **identity_override,
        },
    )

    assert response.status_code == 403
    assert activity_storage == []


@pytest.mark.parametrize("headers", [None, {"Authorization": "Bearer invalid-token"}])
def test_activity_qa_blocks_unauthenticated_or_invalid_tokens(
    authenticated_student,
    activity_storage,
    headers,
):
    response = client.post(
        "/api/analytics/activity",
        headers=headers,
        json={"course_id": "course-qa", "activity_type": "course_view"},
    )

    assert response.status_code == 401
    assert activity_storage == []


def test_activity_qa_blocks_unenrolled_student_without_writing(
    authenticated_student,
    activity_storage,
    monkeypatch,
):
    monkeypatch.setattr(
        routes,
        "verify_student_course_enrollment",
        lambda student_id, course_id, user_token: False,
    )

    response = client.post(
        "/api/analytics/activity",
        headers=authenticated_student,
        json={"course_id": "course-qa", "activity_type": "course_view"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Student is not enrolled in this course"}
    assert activity_storage == []


def test_activity_qa_fails_closed_when_enrollment_check_is_unavailable(
    authenticated_student,
    activity_storage,
):
    response = client.post(
        "/api/analytics/activity",
        headers=authenticated_student,
        json={"course_id": "course-qa", "activity_type": "course_view"},
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Course enrollment verification unavailable"
    }
    assert activity_storage == []

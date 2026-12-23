from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api import routes
from app.api.routes import router
from app.data import supabase_client
from app.data.supabase_client import UnauthorizedUser

app = FastAPI()
app.include_router(router, prefix="/api/analytics")
client = TestClient(app)

STUDENT_A = "11111111-1111-1111-1111-111111111111"
STUDENT_B = "22222222-2222-2222-2222-222222222222"
ACTIVITY_TYPES = [
    "course_view",
    "material_view",
    "material_click",
    "material_download",
]


@pytest.fixture
def auth_as_student_a(monkeypatch):
    def fake_get_user(token: str):
        if token == "token-a":
            return {"id": STUDENT_A}
        raise UnauthorizedUser("Invalid token")

    monkeypatch.setattr(supabase_client, "get_user_from_token", fake_get_user)


@pytest.fixture
def enrolled_student(monkeypatch):
    monkeypatch.setattr(
        routes,
        "verify_student_course_enrollment",
        lambda student_id, course_id, user_token: True,
    )


def _activity_row(row: dict) -> dict:
    return {
        "id": 17,
        **row,
        "created_at": datetime(2026, 12, 16, tzinfo=timezone.utc).isoformat(),
    }


@pytest.mark.parametrize("activity_type", ACTIVITY_TYPES)
def test_log_activity_records_authenticated_student(
    monkeypatch,
    auth_as_student_a,
    enrolled_student,
    activity_type,
):
    captured = {}

    def fake_insert(table, row, user_token=None):
        captured["table"] = table
        captured["row"] = row
        captured["token"] = user_token
        return [_activity_row(row)]

    monkeypatch.setattr(supabase_client, "insert", fake_insert)

    response = client.post(
        "/api/analytics/activity",
        headers={"Authorization": "Bearer token-a"},
        json={
            "course_id": "CS101",
            "material_id": "material-7",
            "activity_type": activity_type,
            "metadata": {"source": "course_page"},
            "student_id": STUDENT_A,
        },
    )

    assert response.status_code == 201
    assert response.json()["student_id"] == STUDENT_A
    assert response.json()["activity_type"] == activity_type
    assert captured["table"] == "student_activity_logs"
    assert captured["row"]["student_id"] == STUDENT_A
    assert captured["row"]["course_id"] == "CS101"
    assert captured["row"]["material_id"] == "material-7"
    assert captured["row"]["metadata"] == {"source": "course_page"}
    assert captured["token"] == "token-a"


@pytest.mark.parametrize(
    "payload",
    [
        {"course_id": "CS101", "activity_type": "unknown"},
        {"course_id": "CS101", "activity_type": ""},
        {"course_id": "   ", "activity_type": "course_view"},
        {"course_id": "\t", "activity_type": "material_view"},
    ],
)
def test_invalid_activity_payload_returns_422(payload, auth_as_student_a):
    response = client.post(
        "/api/analytics/activity",
        headers={"Authorization": "Bearer token-a"},
        json=payload,
    )

    assert response.status_code == 422


def test_unauthenticated_activity_logging_is_rejected(monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "insert",
        lambda *args, **kwargs: pytest.fail("must not insert unauthenticated activity"),
    )

    response = client.post(
        "/api/analytics/activity",
        json={"course_id": "CS101", "activity_type": "course_view"},
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "identity_field",
    [
        {"student_id": STUDENT_B},
        {"metadata": {"student_id": STUDENT_B}},
    ],
)
def test_activity_logging_rejects_student_identity_spoofing(
    monkeypatch,
    auth_as_student_a,
    enrolled_student,
    identity_field,
):
    monkeypatch.setattr(
        supabase_client,
        "insert",
        lambda *args, **kwargs: pytest.fail("spoofed activity must not be inserted"),
    )

    response = client.post(
        "/api/analytics/activity",
        headers={"Authorization": "Bearer token-a"},
        json={
            "course_id": "CS101",
            "activity_type": "course_view",
            **identity_field,
        },
    )

    assert response.status_code == 403


def test_activity_logging_rejects_unverified_course_enrollment(
    monkeypatch,
    auth_as_student_a,
):
    monkeypatch.setattr(
        routes,
        "verify_student_course_enrollment",
        lambda student_id, course_id, user_token: False,
    )
    monkeypatch.setattr(
        supabase_client,
        "insert",
        lambda *args, **kwargs: pytest.fail("unenrolled activity must not be inserted"),
    )

    response = client.post(
        "/api/analytics/activity",
        headers={"Authorization": "Bearer token-a"},
        json={"course_id": "CS101", "activity_type": "course_view"},
    )

    assert response.status_code == 403


def test_activity_logging_fails_closed_when_enrollment_verification_is_unavailable(
    monkeypatch,
    auth_as_student_a,
):
    monkeypatch.setattr(
        supabase_client,
        "insert",
        lambda *args, **kwargs: pytest.fail("unverified activity must not be inserted"),
    )

    response = client.post(
        "/api/analytics/activity",
        headers={"Authorization": "Bearer token-a"},
        json={"course_id": "CS101", "activity_type": "course_view"},
    )

    assert response.status_code == 503
    assert response.json()["detail"] == "Course enrollment verification unavailable"

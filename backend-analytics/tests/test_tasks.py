from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.routes import router
from app.data import supabase_client
from app.data.supabase_client import UnauthorizedUser

app = FastAPI()
app.include_router(router, prefix="/api/analytics")
client = TestClient(app)

STUDENT_A = "11111111-1111-1111-1111-111111111111"
STUDENT_B = "22222222-2222-2222-2222-222222222222"


def _sample_task(task_id: int = 1, student_id: str = STUDENT_A, status: str = "pending") -> dict:
    return {
        "id": task_id,
        "student_id": student_id,
        "course_id": "CS101",
        "title": "Homework 1",
        "due_date": "2026-12-15T12:00:00+00:00",
        "status": status,
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
    }


@pytest.fixture
def auth_as_student_a(monkeypatch):
    def fake_get_user(token: str):
        if token == "token-a":
            return {"id": STUDENT_A}
        if token == "token-b":
            return {"id": STUDENT_B}
        raise UnauthorizedUser("Invalid token")

    monkeypatch.setattr(supabase_client, "get_user_from_token", fake_get_user)


def test_unauthenticated_requests_rejected():
    res = client.get("/api/analytics/tasks")
    assert res.status_code == 401


def test_invalid_token_rejected(auth_as_student_a):
    res = client.get(
        "/api/analytics/tasks",
        headers={"Authorization": "Bearer bad-token"},
    )
    assert res.status_code == 401


def test_create_task_success(monkeypatch, auth_as_student_a):
    captured = {}

    def fake_insert(table, row, user_token=None):
        captured["row"] = row
        captured["token"] = user_token
        return [_sample_task(task_id=10, student_id=row["student_id"])]

    monkeypatch.setattr(supabase_client, "insert", fake_insert)

    res = client.post(
        "/api/analytics/tasks",
        json={"course_id": "CS101", "title": "Homework 1"},
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 201
    assert res.json()["student_id"] == STUDENT_A
    assert captured["row"]["student_id"] == STUDENT_A
    assert captured["token"] == "token-a"


def test_create_task_for_another_student_forbidden(auth_as_student_a):
    res = client.post(
        "/api/analytics/tasks",
        json={"student_id": STUDENT_B, "course_id": "CS101", "title": "Spoofed"},
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 403


def test_list_tasks_encodes_query_and_scopes_to_user(monkeypatch, auth_as_student_a):
    captured_query = {}

    def fake_select(table, query="select=*", user_token=None):
        captured_query["query"] = query
        return [_sample_task(task_id=1, student_id=STUDENT_A)]

    monkeypatch.setattr(supabase_client, "select", fake_select)

    res = client.get(
        "/api/analytics/tasks",
        params={"course_id": "CS 101&status=eq.completed", "open_only": True},
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert f"student_id=eq.{STUDENT_A}" in captured_query["query"]
    assert "course_id=eq.CS%20101%26status%3Deq.completed" in captured_query["query"]
    assert "status=neq.completed" in captured_query["query"]


def test_list_tasks_other_student_forbidden(auth_as_student_a):
    res = client.get(
        "/api/analytics/tasks",
        params={"student_id": STUDENT_B},
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 403


def test_complete_task_success(monkeypatch, auth_as_student_a):
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query="select=*", user_token=None: [_sample_task(task_id=5, student_id=STUDENT_A)],
    )
    monkeypatch.setattr(
        supabase_client,
        "update",
        lambda table, query, data, user_token=None: [_sample_task(task_id=5, student_id=STUDENT_A, status="completed")],
    )

    res = client.patch(
        "/api/analytics/tasks/5/complete",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "completed"


def test_complete_another_students_task_forbidden(monkeypatch, auth_as_student_a):
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query="select=*", user_token=None: [_sample_task(task_id=5, student_id=STUDENT_B)],
    )

    res = client.patch(
        "/api/analytics/tasks/5/complete",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 403


def test_delete_task_success_and_forbidden(monkeypatch, auth_as_student_a):
    # Own task -> 204
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query="select=*", user_token=None: [_sample_task(task_id=7, student_id=STUDENT_A)],
    )
    monkeypatch.setattr(
        supabase_client,
        "delete",
        lambda table, query, user_token=None: [_sample_task(task_id=7, student_id=STUDENT_A)],
    )
    res_ok = client.delete(
        "/api/analytics/tasks/7",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res_ok.status_code == 204

    # Another student's task -> 403
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query="select=*", user_token=None: [_sample_task(task_id=8, student_id=STUDENT_B)],
    )
    res_forbidden = client.delete(
        "/api/analytics/tasks/8",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res_forbidden.status_code == 403


def test_internal_error_is_sanitized(monkeypatch, auth_as_student_a):
    def boom(*args, **kwargs):
        raise RuntimeError("sensitive_db_connection_string_leak")

    monkeypatch.setattr(supabase_client, "select", boom)

    res = client.get(
        "/api/analytics/tasks",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 500
    assert res.json() == {"detail": "Internal server error"}
    assert "sensitive_db_connection_string_leak" not in res.text


# --- Task #121: Logic & Data Validation Tests ---


def test_list_tasks_empty_for_student(monkeypatch, auth_as_student_a):
    monkeypatch.setattr(supabase_client, "select", lambda *args, **kwargs: [])

    res = client.get(
        "/api/analytics/tasks",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 200
    assert res.json() == []


@pytest.mark.parametrize(
    "bad_due_date",
    [
        "not-a-date",
        "2026-13-45T12:00:00Z",
        "2026-02-30T12:00:00+00:00",
    ],
)
def test_create_task_invalid_due_date_rejected(auth_as_student_a, bad_due_date):
    res = client.post(
        "/api/analytics/tasks",
        json={
            "course_id": "CS101",
            "title": "Invalid Date Task",
            "due_date": bad_due_date,
        },
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 422


def test_create_task_valid_due_date_accepted(monkeypatch, auth_as_student_a):
    valid_due_date = "2026-12-20T15:00:00+00:00"

    def fake_insert(table, row, user_token=None):
        task = _sample_task(task_id=11, student_id=row["student_id"])
        task["due_date"] = row["due_date"]
        return [task]

    monkeypatch.setattr(supabase_client, "insert", fake_insert)

    res = client.post(
        "/api/analytics/tasks",
        json={
            "course_id": "CS101",
            "title": "Valid Date Task",
            "due_date": valid_due_date,
        },
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 201
    returned_dt = datetime.fromisoformat(res.json()["due_date"].replace("Z", "+00:00"))
    assert returned_dt == datetime.fromisoformat(valid_due_date)



def test_create_task_invalid_status_rejected(auth_as_student_a):
    res = client.post(
        "/api/analytics/tasks",
        json={
            "course_id": "CS101",
            "title": "Bad Status Task",
            "status": "unknown_status",
        },
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 422


def test_complete_nonexistent_task_returns_404(monkeypatch, auth_as_student_a):
    monkeypatch.setattr(supabase_client, "select", lambda *args, **kwargs: [])

    res = client.patch(
        "/api/analytics/tasks/999/complete",
        headers={"Authorization": "Bearer token-a"},
    )
    assert res.status_code == 404
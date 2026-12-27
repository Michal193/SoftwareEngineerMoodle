from datetime import datetime, timezone
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer
from app.data import supabase_client
from app.main import app
from app.services import authorization_service


@pytest.fixture
def authorized_client():
    app.dependency_overrides.clear()
    lecturer = authorization_service.LecturerPrincipal(
        lecturer_id="lecturer-1",
        access_token="lecturer-token",
    )
    app.dependency_overrides[get_current_lecturer] = lambda: lecturer
    yield TestClient(app)
    app.dependency_overrides.clear()


def valid_assignment(**overrides):
    assignment = {
        "title": "  Assignment 1  ",
        "instructions": "  Complete the exercises  ",
        "due_date": "2026-12-20T12:00:00Z",
        "topic_id": "topic-1",
    }
    assignment.update(overrides)
    return assignment


def test_assignment_creation_returns_201_and_persists_lecturer_attribution(
    authorized_client, monkeypatch
):
    access_checks = []
    writes = []
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: access_checks.append((lecturer_id, course_id)) or True,
    )

    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: [{"id": "topic-1"}])

    def save_assignment(row, access_token):
        assert access_token == "lecturer-token"
        writes.append(row)
        return {
            **row,
            "due_date": "2026-12-20T12:00:00+00:00",
            "created_at": "2026-12-15T10:00:00+00:00",
        }

    monkeypatch.setattr(supabase_client, "create_assignment", save_assignment)

    response = authorized_client.post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
    )

    assert response.status_code == 201
    result = response.json()
    assert result["course_id"] == "course-1"
    assert result["topic_id"] == "topic-1"
    assert result["title"] == "Assignment 1"
    assert result["instructions"] == "Complete the exercises"
    assert result["created_by"] == "lecturer-1"
    assert result["created_at"] == "2026-12-15T10:00:00Z"
    assert access_checks == [("lecturer-1", "course-1")]
    assert len(writes) == 1
    assert str(UUID(writes[0]["id"])) == writes[0]["id"]
    assert writes[0]["id"]
    assert writes[0]["created_by"] == "lecturer-1"
    assert writes[0]["due_date"] == "2026-12-20T12:00:00+00:00"


@pytest.mark.parametrize(
    "payload",
    [
        {"instructions": "Do work", "due_date": "2026-12-20T12:00:00Z"},
        {"title": "Do work", "due_date": "2026-12-20T12:00:00Z"},
        {"title": "Do work", "instructions": "Complete the exercises"},
        valid_assignment(title=""),
        valid_assignment(title="   "),
        valid_assignment(instructions=""),
        valid_assignment(instructions=" \t "),
        valid_assignment(due_date="not-a-date"),
        valid_assignment(due_date=None),
    ],
)
def test_invalid_assignment_request_returns_422(authorized_client, payload):
    response = authorized_client.post(
        "/api/courses/course-1/assignments",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer", "Bearer two tokens"])
def test_missing_or_malformed_lecturer_authentication_returns_401(authorization):
    app.dependency_overrides.clear()
    headers = {} if authorization is None else {"Authorization": authorization}

    response = TestClient(app).post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
        headers=headers,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_lecturer_authentication_provider_unavailable_returns_503(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    app.dependency_overrides.clear()

    response = TestClient(app).post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
        headers={"Authorization": "Bearer lecturer-token"},
    )

    assert response.status_code == 503


def test_unauthorized_lecturer_returns_403_without_persisting(authorized_client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        supabase_client,
        "create_assignment",
        lambda *_: pytest.fail("must not persist an assignment for an unauthorized lecturer"),
    )

    response = authorized_client.post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
    )

    assert response.status_code == 403


def test_course_access_provider_unavailable_returns_503(authorized_client):
    response = authorized_client.post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
    )

    assert response.status_code == 503


def test_create_assignment_adapter_requires_one_dictionary_row(monkeypatch):
    calls = []

    def insert(table, row, access_token):
        calls.append((table, row, access_token))
        return [{"id": row["id"]}]

    monkeypatch.setattr(supabase_client, "insert", insert)

    row = {"id": "assignment-1"}
    assert supabase_client.create_assignment(row, "token") == row
    assert calls == [("assignments", row, "token")]

    for payload in (None, {}, [], [{}, {}], ["not-a-row"]):
        monkeypatch.setattr(supabase_client, "insert", lambda table, row, access_token, result=payload: result)
        with pytest.raises(supabase_client.SupabaseResponseError):
            supabase_client.create_assignment({"id": "assignment-1"}, "token")


def test_assignment_service_checks_access_before_validating_or_persisting(monkeypatch):
    calls = []
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: calls.append((lecturer_id, course_id)) or True,
    )
    monkeypatch.setattr(
        supabase_client,
        "create_assignment",
        lambda row, access_token: calls.append(row) or row,
    )
    lecturer = authorization_service.LecturerPrincipal("lecturer-1", "token")

    from app.services import courses_service

    with pytest.raises(courses_service.InvalidAssignment):
        courses_service.create_assignment(
            "course-1",
            {
                "title": " ",
                "instructions": "Instructions",
                "due_date": datetime(2026, 12, 20, tzinfo=timezone.utc),
            },
            lecturer,
        )

    assert calls == [("lecturer-1", "course-1")]


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        (supabase_client.SupabaseResponseError(), 502),
        (supabase_client.SupabaseNotConfigured(), 503),
        (
            httpx.HTTPStatusError(
                "upstream failure",
                request=httpx.Request("POST", "https://example.supabase.co/rest/v1/assignments"),
                response=httpx.Response(500),
            ),
            502,
        ),
        (
            httpx.ConnectError("unavailable"),
            502,
        ),
    ],
)
def test_supabase_failures_map_to_gateway_statuses(
    authorized_client, monkeypatch, failure, expected_status
):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)

    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: [{"id": "topic-1"}])

    def fail_create(_row, _token):
        raise failure

    monkeypatch.setattr(supabase_client, "create_assignment", fail_create)

    response = authorized_client.post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
    )

    assert response.status_code == expected_status

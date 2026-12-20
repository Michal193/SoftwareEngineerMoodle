from datetime import datetime, timezone
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer, get_current_student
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
        lambda lecturer_id, course_id: access_checks.append((lecturer_id, course_id)) or True,
    )

    def save_assignment(row):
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


def test_lecturer_authentication_provider_unavailable_returns_503():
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

    def insert(table, row):
        calls.append((table, row))
        return [{"id": row["id"]}]

    monkeypatch.setattr(supabase_client, "insert", insert)

    row = {"id": "assignment-1"}
    assert supabase_client.create_assignment(row) == row
    assert calls == [("assignments", row)]

    for payload in (None, {}, [], [{}, {}], ["not-a-row"]):
        monkeypatch.setattr(supabase_client, "insert", lambda table, row, result=payload: result)
        with pytest.raises(supabase_client.SupabaseResponseError):
            supabase_client.create_assignment({"id": "assignment-1"})


def test_assignment_service_checks_access_before_validating_or_persisting(monkeypatch):
    calls = []
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id: calls.append((lecturer_id, course_id)) or True,
    )
    monkeypatch.setattr(
        supabase_client,
        "create_assignment",
        lambda row: calls.append(row) or row,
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

    def fail_create(_row):
        raise failure

    monkeypatch.setattr(supabase_client, "create_assignment", fail_create)

    response = authorized_client.post(
        "/api/courses/course-1/assignments",
        json=valid_assignment(),
    )

    assert response.status_code == expected_status


@pytest.fixture
def authorized_student_client():
    app.dependency_overrides.clear()
    student = authorization_service.StudentPrincipal(
        student_id="student-1",
        access_token="student-token",
    )
    app.dependency_overrides[get_current_student] = lambda: student
    yield TestClient(app)
    app.dependency_overrides.clear()


def stored_assignment(**overrides):
    assignment = {
        "id": "assignment-1",
        "course_id": "course-1",
        "topic_id": "topic-1",
        "title": "Assignment 1",
        "instructions": "Complete the exercises",
        "due_date": "2026-12-20T12:00:00+00:00",
        "created_by": "lecturer-1",
        "created_at": "2026-12-15T10:00:00+00:00",
        "guidelines_storage_path": "assignment-1/guidelines.pdf",
        "guidelines_file_name": "guidelines.pdf",
        "guidelines_content_type": "application/pdf",
        "guidelines_file_size_bytes": 128,
    }
    assignment.update(overrides)
    return assignment


def enroll_student(monkeypatch, enrolled=True):
    checks = []
    monkeypatch.setattr(
        authorization_service,
        "verify_student_enrollment",
        lambda student, course_id: checks.append((student.student_id, course_id)) or enrolled,
    )
    return checks


def test_list_assignments_requires_enrollment_and_returns_course_rows(
    authorized_student_client, monkeypatch
):
    checks = enroll_student(monkeypatch)
    rows = [stored_assignment()]
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "list_assignments",
        lambda course_id, access_token: calls.append((course_id, access_token)) or rows,
    )

    response = authorized_student_client.get("/api/courses/course-1/assignments")

    assert response.status_code == 200
    assert response.json()[0]["id"] == "assignment-1"
    assert response.json()[0]["guidelines_file_name"] == "guidelines.pdf"
    assert calls == [("course-1", "student-token")]
    assert checks == [("student-1", "course-1")]


def test_assignment_detail_is_scoped_to_course_and_requires_enrollment(
    authorized_student_client, monkeypatch
):
    checks = enroll_student(monkeypatch)
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "get_assignment",
        lambda assignment_id, course_id, access_token: calls.append(
            (assignment_id, course_id, access_token)
        )
        or stored_assignment(),
    )

    response = authorized_student_client.get(
        "/api/courses/course-1/assignments/assignment-1",
    )

    assert response.status_code == 200
    assert response.json()["instructions"] == "Complete the exercises"
    assert calls == [("assignment-1", "course-1", "student-token")]
    assert checks == [("student-1", "course-1")]


def test_missing_assignment_returns_404(authorized_student_client, monkeypatch):
    enroll_student(monkeypatch)
    monkeypatch.setattr(supabase_client, "get_assignment", lambda *_: None)

    response = authorized_student_client.get(
        "/api/courses/course-1/assignments/missing",
    )

    assert response.status_code == 404


def test_missing_guidelines_returns_404_without_signing(
    authorized_student_client, monkeypatch
):
    enroll_student(monkeypatch)
    monkeypatch.setattr(
        supabase_client,
        "get_assignment",
        lambda *_: stored_assignment(
            guidelines_storage_path=None,
            guidelines_file_name=None,
        ),
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda *args: pytest.fail("must not sign a URL when no guidelines are attached"),
    )

    response = authorized_student_client.get(
        "/api/courses/course-1/assignments/assignment-1/guidelines/download",
    )

    assert response.status_code == 404


def test_guidelines_download_returns_five_minute_signed_url(
    authorized_student_client, monkeypatch
):
    enroll_student(monkeypatch)
    monkeypatch.setattr(supabase_client, "get_assignment", lambda *_: stored_assignment())
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda path, ttl, token: calls.append((path, ttl, token)) or "https://example.test/signed",
    )

    response = authorized_student_client.get(
        "/api/courses/course-1/assignments/assignment-1/guidelines/download",
    )

    assert response.status_code == 200
    assert response.json() == {
        "download_url": "https://example.test/signed",
        "file_name": "guidelines.pdf",
        "expires_in": 300,
    }
    assert calls == [("assignment-1/guidelines.pdf", 300, "student-token")]


def test_assignment_endpoints_fail_closed_for_unenrolled_student(
    authorized_student_client, monkeypatch
):
    enroll_student(monkeypatch, enrolled=False)
    monkeypatch.setattr(
        supabase_client,
        "list_assignments",
        lambda *_: pytest.fail("must not list assignments before enrollment verification"),
    )

    response = authorized_student_client.get("/api/courses/course-1/assignments")

    assert response.status_code == 403


def test_assignment_endpoints_return_503_when_enrollment_check_is_unavailable(
    authorized_student_client, monkeypatch
):
    def unavailable(*_):
        raise authorization_service.EnrollmentAuthorizationUnavailable

    monkeypatch.setattr(authorization_service, "verify_student_enrollment", unavailable)
    monkeypatch.setattr(
        supabase_client,
        "list_assignments",
        lambda *_: pytest.fail("must not list assignments when enrollment cannot be verified"),
    )

    response = authorized_student_client.get("/api/courses/course-1/assignments")

    assert response.status_code == 503


@pytest.mark.parametrize(
    ("enrollment", "expected_status"),
    [
        (False, 403),
        (
            authorization_service.EnrollmentAuthorizationUnavailable,
            503,
        ),
    ],
)
def test_guidelines_download_fails_closed_when_enrollment_cannot_be_verified(
    authorized_student_client,
    monkeypatch,
    enrollment,
    expected_status,
):
    if enrollment is authorization_service.EnrollmentAuthorizationUnavailable:
        def verify_enrollment(*_):
            raise authorization_service.EnrollmentAuthorizationUnavailable
    else:
        verify_enrollment = lambda *_: enrollment
    monkeypatch.setattr(authorization_service, "verify_student_enrollment", verify_enrollment)
    monkeypatch.setattr(
        supabase_client,
        "get_assignment",
        lambda *_: pytest.fail("must not look up guidelines before enrollment verification"),
    )

    response = authorized_student_client.get(
        "/api/courses/course-1/assignments/assignment-1/guidelines/download",
    )

    assert response.status_code == expected_status


def test_assignment_endpoints_require_student_authentication():
    app.dependency_overrides.clear()

    response = TestClient(app).get("/api/courses/course-1/assignments")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_assignment_list_data_adapter_validates_rows(monkeypatch):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query, access_token: calls.append(
            (table, query, access_token)
        ) or [stored_assignment()],
    )

    assert supabase_client.list_assignments("course-1", "student-token") == [
        stored_assignment()
    ]
    table, query, access_token = calls[0]
    assert table == "assignments"
    assert "course_id=eq.course-1" in query
    assert "order=due_date.asc%2Ccreated_at.asc" in query
    assert access_token == "student-token"

    monkeypatch.setattr(supabase_client, "select", lambda *_: ["invalid row"])
    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.list_assignments("course-1", "student-token")


def test_assignment_detail_data_adapter_scopes_lookup_to_course(monkeypatch):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query, access_token: calls.append(
            (table, query, access_token)
        ) or [stored_assignment()],
    )

    assert supabase_client.get_assignment(
        "assignment-1",
        "course-1",
        "student-token",
    ) == stored_assignment()
    table, query, access_token = calls[0]
    assert table == "assignments"
    assert "id=eq.assignment-1" in query
    assert "course_id=eq.course-1" in query
    assert "limit=1" in query
    assert access_token == "student-token"


def test_assignment_data_adapters_send_student_jwt_to_postgrest(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    student_token = "student-jwt-for-test"
    requests = []

    def fake_get(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(
            200,
            json=[stored_assignment()],
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    assert supabase_client.list_assignments("course-1", student_token)
    assert supabase_client.get_assignment("assignment-1", "course-1", student_token)

    assert len(requests) == 2
    for _, kwargs in requests:
        assert kwargs["headers"]["apikey"] == "test-key"
        assert kwargs["headers"]["Authorization"] == f"Bearer {student_token}"

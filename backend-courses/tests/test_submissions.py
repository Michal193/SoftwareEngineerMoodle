from urllib.parse import parse_qs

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


def submission_record(**overrides):
    row = {
        "id": "submission-1",
        "assignment_id": "assignment-1",
        "course_id": "course-1",
        "student_id": "student-1",
        "student_name": "A Student",
        "file_name": "work.pdf",
        "storage_path": "course-1/assignment-1/work.pdf",
        "file_url": None,
        "submitted_at": "2026-12-15T10:30:00Z",
    }
    row.update(overrides)
    return row


def test_lecturer_retrieves_assignment_submissions_with_signed_file_link(
    authorized_client, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id: calls.append(("access", lecturer_id, course_id)) or True,
    )
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda course_id, assignment_id, access_token: (
            calls.append(("query", course_id, assignment_id, access_token))
            or [submission_record()]
        ),
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda storage_path, expires_in, access_token: (
            calls.append(("sign", storage_path, expires_in, access_token))
            or "https://example.supabase.co/storage/v1/object/sign/submissions/file?token=signed"
        ),
    )

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 200
    assert response.json() == [{
        "id": "submission-1",
        "assignment_id": "assignment-1",
        "course_id": "course-1",
        "student_id": "student-1",
        "student_name": "A Student",
        "file_name": "work.pdf",
        "submitted_at": "2026-12-15T10:30:00Z",
        "file_url": "https://example.supabase.co/storage/v1/object/sign/submissions/file?token=signed",
    }]
    assert calls == [
        ("access", "lecturer-1", "course-1"),
        ("query", "course-1", "assignment-1", "lecturer-token"),
        ("sign", "course-1/assignment-1/work.pdf", 300, "lecturer-token"),
    ]


def test_no_submissions_returns_empty_list(authorized_client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(supabase_client, "get_submissions", lambda *_: [])

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 200
    assert response.json() == []


def test_submission_with_stored_https_url_is_validated(authorized_client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda *_: [submission_record(storage_path=None, file_url="https://example.supabase.co/object/file")],
    )
    validated = []
    monkeypatch.setattr(
        supabase_client,
        "validate_submission_file_url",
        lambda file_url: validated.append(file_url) or file_url,
    )

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 200
    assert response.json()[0]["file_url"] == "https://example.supabase.co/object/file"
    assert validated == ["https://example.supabase.co/object/file"]


@pytest.mark.parametrize(
    "storage_path",
    [
        "../private.pdf",
        "/absolute/file.pdf",
        "course-1\\private.pdf",
        "course-1//file.pdf",
        "submissions/course-1/file.pdf",
    ],
)
def test_unsafe_submission_storage_path_is_rejected(
    authorized_client, monkeypatch, storage_path
):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda *_: [submission_record(storage_path=storage_path)],
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda *_: pytest.fail("must not sign a URL for an unsafe storage path"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 502


@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer", "Bearer two tokens"])
def test_missing_or_malformed_lecturer_authentication_returns_401(authorization):
    app.dependency_overrides.clear()
    headers = {} if authorization is None else {"Authorization": authorization}

    response = TestClient(app).get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
        headers=headers,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_lecturer_authentication_provider_unavailable_returns_503():
    app.dependency_overrides.clear()

    response = TestClient(app).get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
        headers={"Authorization": "Bearer lecturer-token"},
    )

    assert response.status_code == 503


def test_non_instructor_gets_403_without_querying_submissions(authorized_client, monkeypatch):
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda *_: False,
    )
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda *_: pytest.fail("must not query submissions for a non-instructor"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 403


def test_course_role_provider_unavailable_returns_503(authorized_client):
    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 503


def test_blank_course_or_assignment_id_returns_422(authorized_client):
    for path in (
        "/api/courses/%20%20/assignments/assignment-1/submissions",
        "/api/courses/course-1/assignments/%20/submissions",
    ):
        response = authorized_client.get(path)
        assert response.status_code == 422


def test_submissions_query_filters_and_orders_newest_first(monkeypatch):
    requests = []

    def fake_select(table, query, access_token=None):
        requests.append((table, query, access_token))
        return []

    monkeypatch.setattr(supabase_client, "select", fake_select)

    assert supabase_client.get_submissions("course-1", "assignment-1", "lecturer-token") == []
    table, query, access_token = requests[0]
    assert table == "submissions"
    assert parse_qs(query) == {
        "select": ["*"],
        "course_id": ["eq.course-1"],
        "assignment_id": ["eq.assignment-1"],
        "order": ["submitted_at.desc"],
    }
    assert access_token == "lecturer-token"


def test_signed_submission_url_uses_submissions_bucket_and_encodes_path(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(
            200,
            json={"signedURL": "/object/sign/submissions/course-1/work%20file.pdf?token=test"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    signed_url = supabase_client.create_signed_submission_url(
        "course-1/work file.pdf",
        300,
        "lecturer-token",
    )

    assert requests[0][0] == (
        "https://example.supabase.co/storage/v1/object/sign/submissions/"
        "course-1/work%20file.pdf"
    )
    assert requests[0][1]["json"] == {"expiresIn": 300}
    assert requests[0][1]["headers"]["apikey"] == "anon-key"
    assert requests[0][1]["headers"]["Authorization"] == "Bearer lecturer-token"
    assert signed_url == (
        "https://example.supabase.co/storage/v1/object/sign/submissions/"
        "course-1/work%20file.pdf?token=test"
    )


def test_stored_file_url_requires_configured_https_host(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")

    assert supabase_client.validate_submission_file_url(
        "https://example.supabase.co/storage/v1/object/file"
    ) == "https://example.supabase.co/storage/v1/object/file"

    for file_url in (
        "http://example.supabase.co/storage/file",
        "https://other.example/file",
        "https://user:password@example.supabase.co/file",
    ):
        with pytest.raises(supabase_client.SupabaseResponseError):
            supabase_client.validate_submission_file_url(file_url)


def test_non_parseable_submission_timestamp_returns_gateway_error(
    authorized_client, monkeypatch
):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda *_: [submission_record(submitted_at="not-a-timestamp", storage_path=None)],
    )

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 502

from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer, get_current_submission_reader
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
    app.dependency_overrides[get_current_submission_reader] = lambda: lecturer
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
        lambda lecturer_id, course_id, access_token: calls.append(("access", lecturer_id, course_id)) or True,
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
        "create_signed_submission_urls",
        lambda storage_paths, expires_in, access_token: (
            calls.append(("sign", storage_paths, expires_in, access_token))
            or {storage_paths[0]: "https://example.supabase.co/storage/v1/object/sign/submissions/file?token=signed"}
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
        ("sign", ["course-1/assignment-1/work.pdf"], 300, "lecturer-token"),
    ]


def test_no_submissions_returns_empty_list(authorized_client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(supabase_client, "get_submissions", lambda *_: [])

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 200
    assert response.json() == []


def test_ai_submission_download_returns_short_lived_signed_url(
    authorized_client, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "get_submission",
        lambda submission_id, access_token: (
            calls.append(("lookup", submission_id, access_token))
            or submission_record()
        ),
    )
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: (
            calls.append(("access", lecturer_id, course_id, access_token)) or True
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

    response = authorized_client.get("/api/courses/submissions/submission-1/download")

    assert response.status_code == 200
    assert response.json() == {
        "download_url": "https://example.supabase.co/storage/v1/object/sign/submissions/file?token=signed",
        "file_name": "work.pdf",
        "expires_in": 300,
    }
    assert calls == [
        ("lookup", "submission-1", "lecturer-token"),
        ("access", "lecturer-1", "course-1", "lecturer-token"),
        ("sign", "course-1/assignment-1/work.pdf", 300, "lecturer-token"),
    ]


def test_ai_submission_download_hides_missing_submission(
    authorized_client, monkeypatch
):
    monkeypatch.setattr(supabase_client, "get_submission", lambda *_: None)
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda *_: pytest.fail("must not sign a URL for a missing submission"),
    )

    response = authorized_client.get("/api/courses/submissions/missing/download")

    assert response.status_code == 404


def test_ai_submission_download_rejects_non_course_lecturer(
    authorized_client, monkeypatch
):
    monkeypatch.setattr(
        supabase_client,
        "get_submission",
        lambda *_: submission_record(),
    )
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda *_: False,
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda *_: pytest.fail("must not sign a URL for an unauthorized lecturer"),
    )

    response = authorized_client.get("/api/courses/submissions/submission-1/download")

    assert response.status_code == 403


def test_ai_submission_download_allows_student_to_read_own_submission(
    authorized_client, monkeypatch
):
    student = authorization_service.StudentPrincipal("student-1", "student-token")
    app.dependency_overrides[get_current_submission_reader] = lambda: student
    monkeypatch.setattr(
        supabase_client,
        "get_submission",
        lambda *_: submission_record(),
    )
    monkeypatch.setattr(
        authorization_service,
        "verify_student_enrollment",
        lambda user, course_id: user.student_id == "student-1" and course_id == "course-1",
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda storage_path, expires_in, access_token: (
            "https://example.supabase.co/storage/v1/object/sign/submissions/file?token=signed"
        ),
    )

    response = authorized_client.get("/api/courses/submissions/submission-1/download")

    assert response.status_code == 200
    assert response.json()["expires_in"] == 300


def test_ai_submission_download_does_not_allow_student_to_read_another_submission(
    authorized_client, monkeypatch
):
    app.dependency_overrides[get_current_submission_reader] = lambda: (
        authorization_service.StudentPrincipal("student-2", "student-token")
    )
    monkeypatch.setattr(
        supabase_client,
        "get_submission",
        lambda *_: submission_record(),
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda *_: pytest.fail("must not sign another student's submission"),
    )

    response = authorized_client.get("/api/courses/submissions/submission-1/download")

    assert response.status_code == 404


def test_ai_submission_download_rejects_invalid_storage_path(
    authorized_client, monkeypatch
):
    monkeypatch.setattr(
        supabase_client,
        "get_submission",
        lambda *_: submission_record(storage_path="../private.pdf"),
    )
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "create_signed_submission_url",
        lambda *_: pytest.fail("must not sign an unsafe storage path"),
    )

    response = authorized_client.get("/api/courses/submissions/submission-1/download")

    assert response.status_code == 502


def test_stored_non_signed_url_is_not_returned(authorized_client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda *_: [submission_record(storage_path=None, file_url="https://example.supabase.co/object/file")],
    )
    monkeypatch.setattr(
        supabase_client,
        "validate_submission_file_url",
        lambda *_: pytest.fail("stored URLs must not bypass fresh URL signing"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/assignments/assignment-1/submissions",
    )

    assert response.status_code == 502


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
        "create_signed_submission_urls",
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


def test_lecturer_authentication_provider_unavailable_returns_503(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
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


def test_submission_lookup_is_scoped_and_uses_user_token(monkeypatch):
    requests = []

    def fake_select(table, query, access_token=None):
        requests.append((table, query, access_token))
        return []

    monkeypatch.setattr(supabase_client, "select", fake_select)

    assert supabase_client.get_submission("submission-1", "lecturer-token") is None

    table, query, access_token = requests[0]
    assert table == "submissions"
    assert parse_qs(query) == {
        "select": ["*"],
        "id": ["eq.submission-1"],
        "limit": ["1"],
    }
    assert access_token == "lecturer-token"


def test_lecturer_authentication_checks_active_course_staff_role(monkeypatch):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "get_authenticated_user",
        lambda token: calls.append(("identity", token)) or "lecturer-1",
    )
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda table, token, params: (
            calls.append((table, token, params))
            or [{"role": "teaching_assistant", "status": "active"}]
        ),
    )

    lecturer = authorization_service.authenticate_lecturer("Bearer lecturer-token")

    assert lecturer == authorization_service.LecturerPrincipal("lecturer-1", "lecturer-token")
    assert calls[0] == ("identity", "lecturer-token")
    assert calls[1][0:2] == ("profiles", "lecturer-token")
    assert calls[1][2]["id"] == "eq.lecturer-1"


def test_student_role_cannot_authenticate_as_lecturer(monkeypatch):
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda _token: "student-1")
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda *_: [{"role": "student", "status": "active"}],
    )

    with pytest.raises(authorization_service.LecturerNotAuthorized):
        authorization_service.authenticate_lecturer("Bearer student-token")


def test_submission_reader_authentication_accepts_active_student(monkeypatch):
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda _token: "student-1")
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda *_: [{"role": "student", "status": "active"}],
    )

    reader = authorization_service.authenticate_submission_reader("Bearer student-token")

    assert reader == authorization_service.StudentPrincipal("student-1", "student-token")


def test_lecturer_course_access_uses_caller_token_and_staff_membership(monkeypatch):
    requests = []
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda table, token, params: requests.append((table, token, params)) or [{}],
    )

    assert authorization_service.verify_lecturer_course_access(
        "lecturer-1",
        "course-1",
        "lecturer-token",
    )

    assert requests == [
        (
            "course_memberships",
            "lecturer-token",
            {
                "select": "course_id",
                "course_id": "eq.course-1",
                "user_id": "eq.lecturer-1",
                "role": "in.(lecturer,teaching_assistant)",
                "limit": 1,
            },
        )
    ]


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


@pytest.mark.parametrize(
    "signed_url",
    [
        "/object/public/submissions/file?token=test",
        "/object/sign/submissions/file",
    ],
)
def test_signed_submission_url_rejects_non_signed_or_unsigned_urls(
    monkeypatch, signed_url
):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kwargs: httpx.Response(
            200,
            json={"signedURL": signed_url},
            request=httpx.Request("POST", url),
        ),
    )

    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.create_signed_submission_url(
            "course-1/file.pdf",
            300,
            "lecturer-token",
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


def sign_many(monkeypatch, answer, status=200):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(status, json=answer, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    return requests


def test_large_class_is_signed_in_one_request_and_a_missing_file_does_not_fail_the_list(
    authorized_client, monkeypatch
):
    paths = [f"course-1/assignment-1/student-{number}/file.pdf" for number in range(100)]
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "get_submissions",
        lambda *_: [
            submission_record(id=f"submission-{number}", storage_path=path)
            for number, path in enumerate(paths)
        ],
    )
    answer = [
        {"path": path, "error": None, "signedURL": f"/object/sign/submissions/{path}?token=t{number}"}
        for number, path in enumerate(paths)
    ]
    answer[1] = {"path": paths[1], "error": "Either the object does not exist", "signedURL": None}
    requests = sign_many(monkeypatch, answer)

    response = authorized_client.get("/api/courses/course-1/assignments/assignment-1/submissions")

    assert response.status_code == 200
    urls = [row["file_url"] for row in response.json()]
    assert urls[0] == f"https://example.supabase.co/storage/v1/object/sign/submissions/{paths[0]}?token=t0"
    assert urls[1] is None
    assert urls[99].endswith("student-99/file.pdf?token=t99")
    assert len(requests) == 1
    assert requests[0][0] == "https://example.supabase.co/storage/v1/object/sign/submissions"
    assert requests[0][1]["json"] == {"expiresIn": 300, "paths": paths}
    assert requests[0][1]["headers"]["Authorization"] == "Bearer lecturer-token"


def test_signing_many_files_keeps_our_own_address_and_encodes_the_path(monkeypatch):
    path = "course-1/קובץ 1.pdf"
    sign_many(monkeypatch, [
        {"path": path, "error": None, "signedURL": "https://other.example/x?token=t"},
        {"path": "course-2/not-requested.pdf", "error": None, "signedURL": "/x?token=t"},
    ])

    assert supabase_client.create_signed_submission_urls([path], 300, "lecturer-token") == {
        path: "https://example.supabase.co/storage/v1/object/sign/submissions/"
        "course-1/%D7%A7%D7%95%D7%91%D7%A5%201.pdf?token=t"
    }


def test_signing_no_files_sends_no_request(monkeypatch):
    requests = sign_many(monkeypatch, [])
    assert supabase_client.create_signed_submission_urls([], 300, "lecturer-token") == {}
    assert requests == []


@pytest.mark.parametrize(
    "answer",
    [{"signedURL": "/x?token=t"}, ["text"], [{"path": "course-1/a.pdf", "signedURL": "/no-token"}]],
)
def test_invalid_answer_when_signing_many_files_is_rejected(monkeypatch, answer):
    sign_many(monkeypatch, answer)
    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.create_signed_submission_urls(["course-1/a.pdf"], 300, "lecturer-token")

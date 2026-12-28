import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.data import supabase_client
from app.main import app
from app.services import authorization_service

COURSE_ID = "course-1"
ASSIGNMENT_ID = "assignment-1"
STUDENT_ID = "student-1"
STUDENT_TOKEN = "student-token"


@pytest.fixture
def authorized_client():
    app.dependency_overrides.clear()
    student = authorization_service.StudentPrincipal(STUDENT_ID, STUDENT_TOKEN)
    app.dependency_overrides[routes.get_current_student] = lambda: student
    yield TestClient(app)
    app.dependency_overrides.clear()


def install_submission_mocks(monkeypatch, assignment=None, save_error=None, storage_error=None):
    calls = []
    saved = {
        "id": "submission-1",
        "course_id": COURSE_ID,
        "assignment_id": ASSIGNMENT_ID,
        "student_id": STUDENT_ID,
        "file_name": "homework.pdf",
        "storage_path": "course-1/assignment-1/student-1/submission-1.pdf",
        "file_size_bytes": 8,
        "content_type": "application/pdf",
        "submitted_at": "2026-12-20T12:00:00Z",
        "status": "submitted",
    }

    def get_assignment(assignment_id, course_id, access_token):
        calls.append(("assignment", assignment_id, course_id, access_token))
        return assignment if assignment is not None else {
            "id": ASSIGNMENT_ID,
            "course_id": COURSE_ID,
            "due_date": "2999-01-01T00:00:00+00:00",
        }

    def upload_storage_object(bucket, path, content, content_type):
        calls.append(("upload", bucket, path, content, content_type))
        if storage_error:
            raise storage_error

    def create_submission(row, access_token):
        calls.append(("create", row, access_token))
        if save_error:
            raise save_error
        return {**saved, **row}

    def delete_storage_object(bucket, path):
        calls.append(("delete", bucket, path))

    monkeypatch.setattr(authorization_service, "verify_student_enrollment", lambda *_: True)
    monkeypatch.setattr(supabase_client, "get_assignment", get_assignment)
    monkeypatch.setattr(supabase_client, "upload_storage_object", upload_storage_object)
    monkeypatch.setattr(supabase_client, "create_submission", create_submission)
    monkeypatch.setattr(supabase_client, "delete_storage_object", delete_storage_object)
    return calls, saved


def post_submission(client, content=b"%PDF-1.7", filename="homework.pdf", content_type="application/pdf"):
    return client.post(
        f"/api/courses/{COURSE_ID}/assignments/{ASSIGNMENT_ID}/submissions",
        files={"file": (filename, content, content_type)},
    )


def test_submission_happy_path_returns_receipt_and_saves_private_storage_path(
    authorized_client, monkeypatch
):
    calls, _ = install_submission_mocks(monkeypatch)

    response = post_submission(authorized_client)

    assert response.status_code == 201
    assert response.json() == {
        "submission_id": calls[2][1]["id"],
        "course_id": COURSE_ID,
        "assignment_id": ASSIGNMENT_ID,
        "file_name": "homework.pdf",
        "file_size_bytes": len(b"%PDF-1.7"),
        "content_type": "application/pdf",
        "submitted_at": "2026-12-20T12:00:00Z",
        "status": "submitted",
    }
    upload = calls[1]
    assert upload[0:2] == ("upload", "submissions")
    assert upload[2].startswith(
        f"{COURSE_ID}/{ASSIGNMENT_ID}/{STUDENT_ID}/"
    )
    assert str(UUID(upload[2].rsplit("/", 1)[-1].removesuffix(".pdf")))
    assert calls[2][0] == "create"
    assert calls[2][1]["storage_path"] == upload[2]
    assert calls[2][2] == STUDENT_TOKEN


def test_unauthenticated_submission_returns_401():
    app.dependency_overrides.clear()

    response = post_submission(TestClient(app))

    assert response.status_code == 401


def test_authentication_provider_unavailable_returns_503(monkeypatch):
    app.dependency_overrides.clear()
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")

    response = TestClient(app).post(
        f"/api/courses/{COURSE_ID}/assignments/{ASSIGNMENT_ID}/submissions",
        files={"file": ("homework.pdf", b"%PDF-1.7", "application/pdf")},
        headers={"Authorization": "Bearer student-token"},
    )

    assert response.status_code == 503


def test_unenrolled_student_returns_403_before_assignment_lookup(
    authorized_client, monkeypatch
):
    calls, _ = install_submission_mocks(monkeypatch)
    monkeypatch.setattr(authorization_service, "verify_student_enrollment", lambda *_: False)

    response = post_submission(authorized_client)

    assert response.status_code == 403
    assert not any(call[0] in {"assignment", "upload", "create"} for call in calls)


def test_enrollment_provider_unavailable_returns_503(
    authorized_client, monkeypatch
):
    calls, _ = install_submission_mocks(monkeypatch)

    def enrollment_unavailable(*_):
        raise authorization_service.EnrollmentAuthorizationUnavailable

    monkeypatch.setattr(authorization_service, "verify_student_enrollment", enrollment_unavailable)

    response = post_submission(authorized_client)

    assert response.status_code == 503
    assert not any(call[0] in {"assignment", "upload", "create"} for call in calls)


def test_missing_assignment_returns_404_without_upload(authorized_client, monkeypatch):
    calls, _ = install_submission_mocks(monkeypatch, assignment=None)
    monkeypatch.setattr(
        supabase_client,
        "get_assignment",
        lambda *args: calls.append(("assignment-missing", *args)) or None,
    )

    response = post_submission(authorized_client)

    assert response.status_code == 404
    assert not any(call[0] == "upload" for call in calls)


def test_unmerged_assignments_schema_returns_503(authorized_client, monkeypatch):
    calls, _ = install_submission_mocks(monkeypatch)

    def assignments_unavailable(*_):
        raise supabase_client.SupabaseDependencyUnavailable

    monkeypatch.setattr(supabase_client, "get_assignment", assignments_unavailable)

    response = post_submission(authorized_client)

    assert response.status_code == 503
    assert not any(call[0] in {"upload", "create"} for call in calls)


def test_empty_file_returns_400_without_upload(authorized_client, monkeypatch):
    calls, _ = install_submission_mocks(monkeypatch)

    response = post_submission(authorized_client, content=b"")

    assert response.status_code == 400
    assert not any(call[0] == "upload" for call in calls)


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("homework.exe", "application/octet-stream"),
        ("homework.pdf", "text/plain"),
    ],
)
def test_unsupported_or_mismatched_format_returns_400(
    authorized_client, monkeypatch, filename, content_type
):
    calls, _ = install_submission_mocks(monkeypatch)

    response = post_submission(
        authorized_client,
        filename=filename,
        content_type=content_type,
    )

    assert response.status_code == 400
    assert not any(call[0] == "upload" for call in calls)


def test_oversized_file_returns_413_without_upload(authorized_client, monkeypatch):
    calls, _ = install_submission_mocks(monkeypatch)
    monkeypatch.setattr(routes, "MAX_SUBMISSION_SIZE", 4)

    response = post_submission(authorized_client, content=b"12345")

    assert response.status_code == 413
    assert response.json()["detail"] == "The file exceeds the 5 MiB limit"
    assert not any(call[0] == "upload" for call in calls)


def test_storage_configuration_unavailable_returns_503(authorized_client, monkeypatch):
    calls, _ = install_submission_mocks(
        monkeypatch,
        storage_error=supabase_client.SupabaseNotConfigured("storage is not configured"),
    )

    response = post_submission(authorized_client)

    assert response.status_code == 503
    assert not any(call[0] == "create" for call in calls)


def test_database_failure_cleans_up_uploaded_object(authorized_client, monkeypatch):
    error = httpx.ConnectError(
        "database unavailable",
        request=httpx.Request("POST", "https://supabase.example/rest/v1/rpc/create_assignment_submission"),
    )
    calls, _ = install_submission_mocks(monkeypatch, save_error=error)

    response = post_submission(authorized_client)

    assert response.status_code == 502
    upload = next(call for call in calls if call[0] == "upload")
    cleanup = next(call for call in calls if call[0] == "delete")
    assert cleanup == ("delete", "submissions", upload[2])


def test_duplicate_submission_returns_409_and_cleans_up_new_upload(
    authorized_client, monkeypatch
):
    calls, _ = install_submission_mocks(
        monkeypatch,
        save_error=supabase_client.SubmissionAlreadyExists(),
    )

    response = post_submission(authorized_client)

    assert response.status_code == 409
    assert response.json()["detail"] == "You have already submitted this assignment"
    upload = next(call for call in calls if call[0] == "upload")
    assert ("delete", "submissions", upload[2]) in calls


def test_submission_read_is_filtered_to_authenticated_student(
    authorized_client, monkeypatch
):
    calls, saved = install_submission_mocks(monkeypatch)
    monkeypatch.setattr(
        supabase_client,
        "get_student_submission",
        lambda course_id, assignment_id, student_id, token: (
            calls.append(("read", course_id, assignment_id, student_id, token))
            or {**saved, "student_id": student_id}
        ),
    )

    response = authorized_client.get(
        f"/api/courses/{COURSE_ID}/assignments/{ASSIGNMENT_ID}/submissions/me"
    )

    assert response.status_code == 200
    assert response.json()["submission_id"] == saved["id"]
    assert ("read", COURSE_ID, ASSIGNMENT_ID, STUDENT_ID, STUDENT_TOKEN) in calls
    assert "student_id" not in response.json()


def test_submission_query_adapter_filters_by_all_ownership_ids(monkeypatch):
    captured = []
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda table, token, params: captured.append((table, token, params)) or [],
    )

    result = supabase_client.get_student_submission(
        COURSE_ID,
        ASSIGNMENT_ID,
        STUDENT_ID,
        STUDENT_TOKEN,
    )

    assert result is None
    assert captured == [
        (
            "submissions",
            STUDENT_TOKEN,
            {
                "select": (
                    "id,course_id,assignment_id,student_id,file_name,"
                    "file_size_bytes,content_type,submitted_at,status"
                ),
                "course_id": f"eq.{COURSE_ID}",
                "assignment_id": f"eq.{ASSIGNMENT_ID}",
                "student_id": f"eq.{STUDENT_ID}",
                "order": "submitted_at.desc",
                "limit": "1",
            },
        )
    ]


def test_assignment_lookup_is_scoped_to_assignment_and_course(monkeypatch):
    captured = []
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda table, token, params: captured.append((table, token, params)) or [],
    )

    assert supabase_client.get_assignment(
        ASSIGNMENT_ID,
        COURSE_ID,
        STUDENT_TOKEN,
    ) is None
    assert captured == [
        (
            "assignments",
            STUDENT_TOKEN,
            {
                "select": "id,course_id,due_date",
                "id": f"eq.{ASSIGNMENT_ID}",
                "course_id": f"eq.{COURSE_ID}",
                "limit": "1",
            },
        )
    ]


def test_submission_rpc_forwards_student_jwt(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    calls = []
    row = {
        "id": "submission-1",
        "course_id": COURSE_ID,
        "assignment_id": ASSIGNMENT_ID,
        "student_id": STUDENT_ID,
        "file_name": "homework.pdf",
        "storage_path": "course-1/assignment-1/student-1/file.pdf",
        "file_size_bytes": 8,
        "content_type": "application/pdf",
        "submitted_at": "2026-12-20T12:00:00Z",
        "status": "submitted",
    }

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(
            200,
            json=row,
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)

    assert supabase_client.create_submission(row, STUDENT_TOKEN) == row
    url, options = calls[0]
    assert url == (
        "https://supabase.example/rest/v1/rpc/create_assignment_submission"
    )
    assert options["headers"]["apikey"] == "anon-key"
    assert options["headers"]["Authorization"] == f"Bearer {STUDENT_TOKEN}"
    assert options["json"]["p_student_id"] == STUDENT_ID
    assert "service_role" not in options["headers"]["apikey"]


def test_submission_rpc_translates_duplicate_assignment_conflict(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")

    def fake_post(url, **kwargs):
        return httpx.Response(
            409,
            json={
                "code": "23505",
                "message": "Student already submitted this assignment",
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)

    with pytest.raises(supabase_client.SubmissionAlreadyExists):
        supabase_client.create_submission(
            {
                "id": "submission-1",
                "course_id": COURSE_ID,
                "assignment_id": ASSIGNMENT_ID,
                "student_id": STUDENT_ID,
                "file_name": "homework.pdf",
                "storage_path": "course-1/assignment-1/student-1/homework.pdf",
                "file_size_bytes": 8,
                "content_type": "application/pdf",
            },
            STUDENT_TOKEN,
        )


def test_submission_after_the_due_date_is_refused_without_upload(authorized_client, monkeypatch):
    calls, _ = install_submission_mocks(
        monkeypatch,
        assignment={"id": ASSIGNMENT_ID, "course_id": COURSE_ID, "due_date": "2020-01-01T00:00:00+00:00"},
    )

    response = post_submission(authorized_client)

    assert response.status_code == 410
    assert response.json()["detail"] == "The assignment due date has passed"
    assert not any(call[0] in {"upload", "create"} for call in calls)


def test_due_date_that_passes_during_the_upload_is_refused_by_the_database(
    authorized_client, monkeypatch
):
    calls, _ = install_submission_mocks(
        monkeypatch, save_error=supabase_client.SubmissionDeadlinePassed()
    )

    response = post_submission(authorized_client)

    assert response.status_code == 410
    upload = next(call for call in calls if call[0] == "upload")
    assert ("delete", "submissions", upload[2]) in calls


def test_submission_rpc_translates_the_due_date_error(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setattr(
        supabase_client.httpx,
        "post",
        lambda url, **_: httpx.Response(
            400,
            json={"code": "P0001", "message": "The assignment due date has passed"},
            request=httpx.Request("POST", url),
        ),
    )
    row = dict.fromkeys(
        ("id", "course_id", "assignment_id", "student_id", "file_name", "storage_path",
         "file_size_bytes", "content_type"),
        "x",
    )

    with pytest.raises(supabase_client.SubmissionDeadlinePassed):
        supabase_client.create_submission(row, STUDENT_TOKEN)


UNCLEAR_ERRORS = [
    httpx.ReadTimeout("no answer"),
    supabase_client.SupabaseResponseError("broken answer"),
    httpx.HTTPStatusError(
        "gateway timeout",
        request=httpx.Request("POST", "https://supabase.example"),
        response=httpx.Response(504),
    ),
]


@pytest.mark.parametrize("error", UNCLEAR_ERRORS)
def test_saved_submission_with_a_lost_answer_returns_its_receipt_and_keeps_the_file(
    authorized_client, monkeypatch, error
):
    calls, saved = install_submission_mocks(monkeypatch, save_error=error)

    def stored_submission(*_):
        row = next(call[1] for call in calls if call[0] == "create")
        return {**saved, **row}

    monkeypatch.setattr(supabase_client, "get_student_submission", stored_submission)

    response = post_submission(authorized_client)

    assert response.status_code == 201
    assert not any(call[0] == "delete" for call in calls)


@pytest.mark.parametrize("error", UNCLEAR_ERRORS)
def test_unclear_result_reports_failure_but_never_deletes_the_file(
    authorized_client, monkeypatch, error
):
    calls, _ = install_submission_mocks(monkeypatch, save_error=error)
    monkeypatch.setattr(supabase_client, "get_student_submission", lambda *_: None)

    response = post_submission(authorized_client)

    assert response.status_code == 502
    assert not any(call[0] == "delete" for call in calls)


def test_submission_does_not_run_on_the_server_event_loop(authorized_client, monkeypatch):
    install_submission_mocks(monkeypatch)
    loop_threads, service_threads = [], []
    read_upload = routes._read_validated_upload

    async def tracked_read(*args):
        loop_threads.append(threading.get_ident())
        return await read_upload(*args)

    monkeypatch.setattr(routes, "_read_validated_upload", tracked_read)
    monkeypatch.setattr(
        authorization_service,
        "verify_student_enrollment",
        lambda *_: service_threads.append(threading.get_ident()) or True,
    )

    assert post_submission(authorized_client).status_code == 201
    assert service_threads and service_threads[0] != loop_threads[0]


@pytest.fixture
def storage_calls(monkeypatch):
    for name, value in {
        "SUPABASE_URL": "https://supabase.example",
        "SUPABASE_KEY": "anon-key",
        "SUPABASE_STORAGE_USER_EMAIL": "uploader@example.test",
        "SUPABASE_STORAGE_USER_PASSWORD": "test-only",
    }.items():
        monkeypatch.setenv(name, value)
    calls = {"sign_in": 0, "upload": 0, "upload_status": 200, "expires_in": 3600}

    def fake_post(url, **_):
        request = httpx.Request("POST", url)
        if "/auth/v1/token" in url:
            calls["sign_in"] += 1
            return httpx.Response(200, request=request, json={
                "access_token": f"token-{calls['sign_in']}",
                "expires_in": calls["expires_in"],
                "user": {"app_metadata": {"storage_role": "course_materials_uploader"}},
            })
        calls["upload"] += 1
        return httpx.Response(calls["upload_status"], request=request, json={})

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)
    supabase_client._forget_uploader_token()
    yield calls
    supabase_client._forget_uploader_token()


def upload_file(number=0):
    supabase_client.upload_storage_object("submissions", f"c/a/s/{number}.pdf", b"x", "application/pdf")


def test_uploads_that_start_together_share_one_uploader_sign_in(storage_calls):
    with ThreadPoolExecutor(20) as pool:
        list(pool.map(upload_file, range(100)))

    assert storage_calls["upload"] == 100
    assert storage_calls["sign_in"] == 1


def test_uploader_signs_in_again_when_the_token_is_about_to_expire(storage_calls):
    storage_calls["expires_in"] = 60
    upload_file()
    upload_file()

    assert storage_calls["sign_in"] == 2


def test_uploader_signs_in_again_after_storage_refused_the_token(storage_calls):
    storage_calls["upload_status"] = 401
    with pytest.raises(httpx.HTTPStatusError):
        upload_file()
    storage_calls["upload_status"] = 200
    upload_file()

    assert storage_calls["sign_in"] == 2

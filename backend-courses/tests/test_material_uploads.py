import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.data import supabase_client
from app.main import app
from app.services import authorization_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def clear_auth_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def install_supabase_mocks(monkeypatch, topics=None, insert_error=None, storage_error=None):
    stored_rows = []
    uploads = []
    deletions = []
    supabase_calls = []

    def select(table, query="select=*", access_token=None):
        supabase_calls.append(("select", table))
        if table == "topics":
            return topics or []
        if table == "materials":
            return stored_rows
        raise AssertionError(f"Unexpected table: {table}")

    def upload_storage_object(bucket, path, content, content_type):
        supabase_calls.append(("upload_storage_object", bucket))
        if storage_error:
            raise storage_error
        uploads.append((bucket, path, content, content_type))

    def insert(table, row, access_token=None):
        supabase_calls.append(("insert", table))
        if insert_error:
            raise insert_error
        assert table == "materials"
        assert access_token == "lecturer-token"
        stored_rows.append(row)
        return [row]

    def delete_storage_object(bucket, path):
        supabase_calls.append(("delete_storage_object", bucket))
        deletions.append((bucket, path))

    lecturer = authorization_service.LecturerPrincipal(
        lecturer_id="lecturer-1",
        access_token="lecturer-token",
    )
    app.dependency_overrides[routes.get_current_lecturer] = lambda: lecturer
    app.dependency_overrides[routes.get_current_user] = (
        lambda: authorization_service.UserPrincipal("lecturer-1", "lecturer-token")
    )
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: True,
    )
    monkeypatch.setattr(authorization_service, "verify_course_membership", lambda *_: True)
    monkeypatch.setattr(supabase_client, "select", select)
    monkeypatch.setattr(supabase_client, "upload_storage_object", upload_storage_object)
    monkeypatch.setattr(supabase_client, "insert", insert)
    monkeypatch.setattr(supabase_client, "delete_storage_object", delete_storage_object)
    return stored_rows, uploads, deletions, supabase_calls


def post_pdf(course_id="course-1", content=b"%PDF-1.7\n", **kwargs):
    headers = kwargs.pop("headers", {"Authorization": "Bearer lecturer-token"})
    return client.post(
        f"/api/courses/{course_id}/materials",
        data={"title": "Lecture notes", **kwargs.pop("data", {})},
        files={"file": kwargs.pop("file", ("notes.pdf", content, "application/pdf"))},
        headers=headers,
    )


def test_upload_persists_metadata_and_private_storage_object(monkeypatch):
    stored_rows, uploads, _, _ = install_supabase_mocks(monkeypatch)
    authorization_checks = []
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: authorization_checks.append(
            (lecturer_id, course_id)
        )
        or True,
    )

    response = post_pdf(course_id="not-checked-here")

    assert response.status_code == 201
    result = response.json()
    assert result["course_id"] == "not-checked-here"
    assert result["title"] == "Lecture notes"
    assert result["file_name"] == "notes.pdf"
    assert result["file_url"] == ""
    assert len(uploads) == 1
    assert uploads[0][0] == "course-materials"
    assert uploads[0][2] == b"%PDF-1.7\n"
    assert stored_rows[0]["storage_path"] == uploads[0][1]
    assert uploads[0][1] == f"not-checked-here/{result['id']}.pdf"
    assert stored_rows[0]["file_size_bytes"] == len(b"%PDF-1.7\n")
    assert authorization_checks == [("lecturer-1", "not-checked-here")]


@pytest.mark.parametrize(
    ("failure", "expected_status"),
    [
        ("unauthenticated", 401),
        ("identity_provider", 503),
        ("lecturer_provider", 503),
        ("not_course_lecturer", 403),
    ],
)
def test_upload_rejects_unauthorized_caller_before_supabase(
    monkeypatch, failure, expected_status
):
    _, _, _, supabase_calls = install_supabase_mocks(monkeypatch)
    if failure in {"unauthenticated", "identity_provider"}:
        app.dependency_overrides.clear()

    def authenticate_lecturer(authorization):
        if failure == "unauthenticated":
            raise authorization_service.LecturerAuthenticationRequired
        if failure == "identity_provider":
            raise authorization_service.AuthenticationProviderUnavailable
        return authorization_service.LecturerPrincipal(
            lecturer_id="user-1",
            access_token="user-token",
        )

    def verify_lecturer_course_access(lecturer_id, course_id, access_token):
        if failure == "lecturer_provider":
            raise authorization_service.EnrollmentAuthorizationUnavailable
        return failure != "not_course_lecturer"

    monkeypatch.setattr(
        authorization_service,
        "authenticate_lecturer",
        authenticate_lecturer,
    )
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        verify_lecturer_course_access,
    )
    if failure == "not_course_lecturer":
        student = authorization_service.LecturerPrincipal(
            lecturer_id="student-1",
            access_token="student-token",
        )
        app.dependency_overrides[routes.get_current_lecturer] = lambda: student

    headers = {} if failure == "unauthenticated" else {
        "Authorization": "Bearer user-token",
    }
    response = post_pdf(headers=headers)

    assert response.status_code == expected_status
    assert supabase_calls == []


def test_uploaded_material_appears_in_course_list(monkeypatch):
    stored_rows, _, _, _ = install_supabase_mocks(monkeypatch)
    upload_response = post_pdf()
    assert upload_response.status_code == 201

    response = client.get("/api/courses/course-1/materials")

    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [stored_rows[0]["id"]]


def test_upload_accepts_file_at_configured_size_limit(monkeypatch):
    monkeypatch.setattr(routes, "MAX_FILE_SIZE", 4)
    install_supabase_mocks(monkeypatch)

    response = post_pdf(content=b"1234")

    assert response.status_code == 201


def test_upload_rejects_file_over_size_limit(monkeypatch):
    monkeypatch.setattr(routes, "MAX_FILE_SIZE", 4)
    _, uploads, _, _ = install_supabase_mocks(monkeypatch)

    response = post_pdf(content=b"12345")

    assert response.status_code == 413
    assert "25 MiB" in response.json()["detail"]
    assert uploads == []


def test_upload_rejects_empty_file(monkeypatch):
    _, uploads, _, _ = install_supabase_mocks(monkeypatch)

    response = post_pdf(content=b"")

    assert response.status_code == 400
    assert "empty" in response.json()["detail"]
    assert uploads == []


def test_upload_rejects_empty_title(monkeypatch):
    _, uploads, _, _ = install_supabase_mocks(monkeypatch)

    response = client.post(
        "/api/courses/course-1/materials",
        data={"title": "   "},
        files={"file": ("notes.pdf", b"pdf", "application/pdf")},
    )

    assert response.status_code == 400
    assert uploads == []


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("notes.pdf", "application/pdf"),
        ("notes.doc", "application/msword"),
        (
            "notes.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("notes.ppt", "application/vnd.ms-powerpoint"),
        (
            "notes.pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ),
        ("notes.xls", "application/vnd.ms-excel"),
        (
            "notes.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        ("notes.txt", "text/plain"),
        ("notes.csv", "text/csv"),
        ("notes.csv", "application/vnd.ms-excel"),
    ],
)
def test_upload_accepts_allowlisted_file_types(monkeypatch, filename, content_type):
    install_supabase_mocks(monkeypatch)

    response = post_pdf(
        file=(filename, b"study material", content_type),
    )

    assert response.status_code == 201


def test_upload_accepts_topic_belonging_to_course(monkeypatch):
    stored_rows, _, _, _ = install_supabase_mocks(
        monkeypatch,
        topics=[{"id": "topic-1"}],
    )

    response = post_pdf(data={"topic_id": "topic-1"})

    assert response.status_code == 201
    assert stored_rows[0]["topic_id"] == "topic-1"


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("malware.exe", "application/octet-stream"),
        ("notes.pdf", "text/plain"),
    ],
)
def test_upload_rejects_disallowed_or_mismatched_file_type(
    monkeypatch, filename, content_type
):
    _, uploads, _, _ = install_supabase_mocks(monkeypatch)

    response = post_pdf(
        file=(filename, b"file bytes", content_type),
    )

    assert response.status_code == 400
    assert uploads == []


def test_upload_rejects_blank_course_id(monkeypatch):
    _, uploads, _, _ = install_supabase_mocks(monkeypatch)

    response = post_pdf(course_id="%20")

    assert response.status_code == 400
    assert uploads == []


def test_upload_rejects_topic_from_another_course(monkeypatch):
    _, uploads, _, _ = install_supabase_mocks(monkeypatch, topics=[])

    response = post_pdf(data={"topic_id": "topic-other-course"})

    assert response.status_code == 404
    assert uploads == []


def test_storage_failure_does_not_create_metadata(monkeypatch):
    error = httpx.ConnectError(
        "storage unavailable",
        request=httpx.Request("POST", "https://supabase.example/storage"),
    )
    stored_rows, _, _, _ = install_supabase_mocks(monkeypatch, storage_error=error)

    response = post_pdf()

    assert response.status_code == 502
    assert stored_rows == []


def test_metadata_failure_removes_uploaded_object(monkeypatch):
    error = httpx.ConnectError(
        "database unavailable",
        request=httpx.Request("POST", "https://supabase.example/rest/v1/materials"),
    )
    stored_rows, uploads, deletions, _ = install_supabase_mocks(
        monkeypatch,
        insert_error=error,
    )

    response = post_pdf()

    assert response.status_code == 502
    assert stored_rows == []
    assert len(uploads) == 1
    assert deletions == [("course-materials", uploads[0][1])]
    list_response = client.get("/api/courses/course-1/materials")
    assert list_response.status_code == 200
    assert list_response.json() == []


def test_storage_config_requires_dedicated_uploader_credentials(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.delenv("SUPABASE_STORAGE_USER_EMAIL", raising=False)
    monkeypatch.delenv("SUPABASE_STORAGE_USER_PASSWORD", raising=False)

    with pytest.raises(supabase_client.SupabaseNotConfigured):
        supabase_client._storage_config()


def test_storage_config_authenticates_only_uploader_role(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setenv("SUPABASE_STORAGE_USER_EMAIL", "uploader@example.test")
    monkeypatch.setenv("SUPABASE_STORAGE_USER_PASSWORD", "configured-password")
    requests = []

    class AuthResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "access_token": "user-access-token",
                "user": {
                    "app_metadata": {
                        "storage_role": "course_materials_uploader",
                    },
                },
            }

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        return AuthResponse()

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)

    storage_url, anon_key, access_token = supabase_client._storage_config()

    assert storage_url == "https://supabase.example"
    assert anon_key == "anon-key"
    assert access_token == "user-access-token"
    assert requests[0][0] == "https://supabase.example/auth/v1/token?grant_type=password"


def test_storage_config_rejects_user_without_uploader_role(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.setenv("SUPABASE_STORAGE_USER_EMAIL", "student@example.test")
    monkeypatch.setenv("SUPABASE_STORAGE_USER_PASSWORD", "configured-password")

    class AuthResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "access_token": "user-access-token",
                "user": {"app_metadata": {"role": "student"}},
            }

    monkeypatch.setattr(supabase_client.httpx, "post", lambda *args, **kwargs: AuthResponse())

    with pytest.raises(supabase_client.SupabaseNotConfigured):
        supabase_client._storage_config()


def test_upload_endpoint_returns_503_without_storage_credentials(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    monkeypatch.delenv("SUPABASE_STORAGE_USER_EMAIL", raising=False)
    monkeypatch.delenv("SUPABASE_STORAGE_USER_PASSWORD", raising=False)
    lecturer = authorization_service.LecturerPrincipal(
        lecturer_id="lecturer-1",
        access_token="lecturer-token",
    )
    app.dependency_overrides[routes.get_current_lecturer] = lambda: lecturer
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: True,
    )

    response = post_pdf()

    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]


def test_storage_requests_use_authenticated_uploader_token(monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "_storage_config",
        lambda: ("https://supabase.example", "anon-key", "uploader-access-token"),
    )
    requests = []

    def fake_post(url, **kwargs):
        requests.append(("POST", url, kwargs))
        return httpx.Response(200, request=httpx.Request("POST", url))

    def fake_request(method, url, **kwargs):
        requests.append((method, url, kwargs))
        return httpx.Response(200, request=httpx.Request(method, url))

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)
    monkeypatch.setattr(supabase_client.httpx, "request", fake_request)

    supabase_client.upload_storage_object(
        "course-materials",
        "material-id.pdf",
        b"%PDF-1.7",
        "application/pdf",
    )
    supabase_client.delete_storage_object("course-materials", "material-id.pdf")

    assert len(requests) == 2
    for _, _, options in requests:
        assert options["headers"]["apikey"] == "anon-key"
        assert options["headers"]["Authorization"] == "Bearer uploader-access-token"

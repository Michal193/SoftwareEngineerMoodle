from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_student
from app.data import supabase_client
from app.main import app
from app.services import authorization_service


@pytest.fixture
def authorized_client():
    app.dependency_overrides.clear()
    app.dependency_overrides[get_current_student] = lambda: authorization_service.StudentPrincipal(
        student_id="student-1",
        access_token="student-token",
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def enroll_student(monkeypatch):
    monkeypatch.setattr(
        authorization_service,
        "verify_student_enrollment",
        lambda student, course_id: student.student_id == "student-1" and course_id == "course-1",
    )


def material_record(**overrides):
    material = {
        "id": "material-1",
        "course_id": "course-1",
        "storage_path": "course-1/lecture notes.pdf",
        "file_name": "lecture notes.pdf",
    }
    material.update(overrides)
    return material


def test_material_lookup_is_scoped_to_material_and_course(monkeypatch):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query, access_token: calls.append((table, query, access_token))
        or [material_record()],
    )

    material = supabase_client.get_material("material-1", "course-1", "student-token")

    assert material == material_record()
    table, query, access_token = calls[0]
    assert access_token == "student-token"
    assert table == "materials"
    assert parse_qs(query) == {
        "select": ["*"],
        "id": ["eq.material-1"],
        "course_id": ["eq.course-1"],
        "limit": ["1"],
    }


def test_download_for_enrolled_student_returns_signed_url(authorized_client, monkeypatch):
    enroll_student(monkeypatch)
    lookups = []
    signatures = []
    monkeypatch.setattr(
        supabase_client,
        "get_material",
        lambda material_id, course_id, access_token: (
            lookups.append((material_id, course_id)) or material_record()
        ),
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda storage_path, expires_in, access_token: signatures.append(
            (storage_path, expires_in, access_token)
        )
        or "https://example.supabase.co/storage/v1/object/sign/course-materials/course-1/file?token=secret",
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 200
    assert response.json() == {
        "download_url": "https://example.supabase.co/storage/v1/object/sign/course-materials/course-1/file?token=secret",
        "file_name": "lecture notes.pdf",
        "expires_in": 300,
    }
    assert lookups == [("material-1", "course-1")]
    assert signatures == [("course-1/lecture notes.pdf", 300, "student-token")]


def test_missing_material_returns_404(authorized_client, monkeypatch):
    enroll_student(monkeypatch)
    monkeypatch.setattr(supabase_client, "get_material", lambda material_id, course_id, access_token: None)
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda *args: pytest.fail("must not sign a URL for a missing material"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/missing/download",
    )

    assert response.status_code == 404


def test_material_from_another_course_is_not_found(authorized_client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_student_enrollment", lambda student_id, course_id: True)
    lookups = []
    monkeypatch.setattr(
        supabase_client,
        "get_material",
        lambda material_id, course_id, access_token: lookups.append((material_id, course_id)) or None,
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda *args: pytest.fail("must not sign a URL for another course's material"),
    )

    response = authorized_client.get(
        "/api/courses/course-2/materials/material-1/download",
    )

    assert response.status_code == 404
    assert lookups == [("material-1", "course-2")]


@pytest.mark.parametrize(
    "material",
    [
        {"id": "material-1", "course_id": "course-1"},
        material_record(storage_path=""),
        material_record(storage_path="../private.pdf"),
        material_record(storage_path="course-materials/course-1/file.pdf"),
    ],
)
def test_invalid_or_missing_storage_path_returns_400(authorized_client, monkeypatch, material):
    enroll_student(monkeypatch)
    monkeypatch.setattr(supabase_client, "get_material", lambda material_id, course_id, access_token: material)
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda *args: pytest.fail("must not sign an invalid storage path"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 400


def test_unenrolled_student_gets_forbidden_without_material_lookup(authorized_client, monkeypatch):
    lookups = []
    monkeypatch.setattr(authorization_service, "verify_student_enrollment", lambda student_id, course_id: False)
    monkeypatch.setattr(
        supabase_client,
        "get_material",
        lambda *args: lookups.append(args) or material_record(),
    )
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda *args: pytest.fail("must not sign a URL for an unenrolled student"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 403
    assert lookups == []


@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer"])
def test_missing_or_malformed_authentication_returns_401(authorization):
    app.dependency_overrides.clear()
    headers = {} if authorization is None else {"Authorization": authorization}

    response = TestClient(app).get(
        "/api/courses/course-1/materials/material-1/download",
        headers=headers,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_authentication_provider_unavailable_fails_closed(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    app.dependency_overrides.clear()

    response = TestClient(app).get(
        "/api/courses/course-1/materials/material-1/download",
        headers={"Authorization": "Bearer token"},
    )

    assert response.status_code == 503


def test_enrollment_provider_unavailable_fails_closed(authorized_client, monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "get_material",
        lambda *args: pytest.fail("must not look up material when enrollment cannot be verified"),
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 503


def http_status_error():
    request = httpx.Request("GET", "https://example.supabase.co/rest/v1/materials")
    response = httpx.Response(500, request=request)
    return httpx.HTTPStatusError("upstream failure", request=request, response=response)


def raise_error(error):
    raise error


@pytest.mark.parametrize("failure_point", ["lookup", "signing"])
def test_supabase_http_errors_return_502(authorized_client, monkeypatch, failure_point):
    enroll_student(monkeypatch)
    if failure_point == "lookup":
        monkeypatch.setattr(supabase_client, "get_material", lambda *args: raise_error(http_status_error()))
    else:
        monkeypatch.setattr(supabase_client, "get_material", lambda *args: material_record())
        monkeypatch.setattr(
            supabase_client,
            "create_signed_material_url",
            lambda *args: raise_error(http_status_error()),
        )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 502


def test_supabase_network_error_returns_502(authorized_client, monkeypatch):
    enroll_student(monkeypatch)
    monkeypatch.setattr(supabase_client, "get_material", lambda *args: material_record())
    monkeypatch.setattr(
        supabase_client,
        "create_signed_material_url",
        lambda *args: raise_error(httpx.ConnectError("unavailable")),
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 502


def test_missing_supabase_configuration_returns_503(authorized_client, monkeypatch):
    enroll_student(monkeypatch)
    monkeypatch.setattr(
        supabase_client,
        "get_material",
        lambda *args: raise_error(supabase_client.SupabaseNotConfigured()),
    )

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 503


def test_signed_url_helper_uses_private_bucket_and_encodes_path(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(
            200,
            json={"signedURL": "/object/sign/course-materials/course-1/lecture%20notes.pdf?token=test"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    signed_url = supabase_client.create_signed_material_url(
        "course-1/lecture notes.pdf",
        300,
        "student-token",
    )

    assert requests[0][0] == (
        "https://example.supabase.co/storage/v1/object/sign/course-materials/course-1/lecture%20notes.pdf"
    )
    assert requests[0][1]["json"] == {"expiresIn": 300}
    assert requests[0][1]["headers"]["apikey"] == "test-key"
    assert requests[0][1]["headers"]["Authorization"] == "Bearer student-token"
    assert signed_url == (
        "https://example.supabase.co/storage/v1/object/sign/course-materials/"
        "course-1/lecture%20notes.pdf?token=test"
    )


def test_postgrest_material_lookup_uses_api_key_as_bearer(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    requests = []

    def fake_get(url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", fake_get)

    assert supabase_client.get_material("material-1", "course-1") is None

    headers = requests[0][1]["headers"]
    assert headers["apikey"] == "test-key"
    assert headers["Authorization"] == "Bearer test-key"


def test_signed_url_helper_rejects_http_absolute_url(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")

    def fake_post(url, **kwargs):
        return httpx.Response(
            200,
            json={"signedURL": "http://example.supabase.co/storage/v1/object/sign/file?token=test"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)

    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.create_signed_material_url("course-1/file.pdf", 300, "student-token")


@pytest.mark.parametrize("failure", ["invalid_json", "invalid_payload", "http_error"])
def test_storage_adapter_failures_return_502(
    authorized_client,
    monkeypatch,
    failure,
):
    enroll_student(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    monkeypatch.setattr(
        supabase_client,
        "get_material",
        lambda material_id, course_id, access_token: material_record(),
    )

    def fake_post(url, **kwargs):
        request = httpx.Request("POST", url)
        if failure == "http_error":
            return httpx.Response(500, request=request)
        if failure == "invalid_json":
            return httpx.Response(200, content=b"not-json", request=request)
        return httpx.Response(200, json={"unexpected": "payload"}, request=request)

    monkeypatch.setattr(httpx, "post", fake_post)

    response = authorized_client.get(
        "/api/courses/course-1/materials/material-1/download",
    )

    assert response.status_code == 502

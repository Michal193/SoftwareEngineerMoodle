"""AB#280: an outage of backend-ai or Supabase never breaks or leaks from backend-courses."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer, get_current_student
from app.main import app
from app.services import authorization_service

SECRET = "secret-host.internal:5432"


@pytest.fixture
def client():
    # False: return the answer the user would get, instead of raising the error in the test
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def supabase_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")


@pytest.fixture
def broken_route():
    """Add temporary routes that fail in ways no real route handles."""
    def add(error: Exception) -> str:
        @app.get("/test-only/broken")
        def broken():
            raise error
        return "/test-only/broken"

    routes_before = list(app.router.routes)
    yield add
    app.router.routes[:] = routes_before


@pytest.fixture
def logged_in(monkeypatch):
    """A lecturer and a student of the course. Login itself is tested elsewhere."""
    app.dependency_overrides[get_current_lecturer] = lambda: authorization_service.LecturerPrincipal(
        lecturer_id="lecturer-1", access_token="lecturer-token"
    )
    app.dependency_overrides[get_current_student] = lambda: authorization_service.StudentPrincipal(
        student_id="student-1", access_token="student-token"
    )
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *a, **k: True)
    monkeypatch.setattr(authorization_service, "verify_student_enrollment", lambda *a, **k: True)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def only_supabase_is_up(supabase_env, monkeypatch):
    """Every server except Supabase refuses the connection. Returns the hosts that were called."""
    called_hosts = []

    def network(url, answer):
        called_hosts.append(httpx.URL(url).host)
        if called_hosts[-1] != "example.supabase.co":
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json=answer, request=httpx.Request("GET", url))

    material = {"id": "material-1", "storage_path": "course-1/notes.pdf", "file_name": "notes.pdf"}

    def post(url, json=None, **kwargs):
        if "/storage/v1/object/sign/" in url:
            return network(url, {"signedURL": "/object/sign/course-materials/course-1/notes.pdf?token=t"})
        return network(url, [{**json, "created_at": "2026-12-27T10:00:00+00:00"}])

    monkeypatch.setattr(httpx, "get", lambda url, **kwargs: network(url, [material]))
    monkeypatch.setattr(httpx, "post", post)
    return called_hosts


NEW_ASSIGNMENT = {"title": "Task", "instructions": "Do it", "due_date": "2026-12-30T12:00:00Z"}


def test_courses_work_while_ai_is_down(client, logged_in, only_supabase_is_up):
    download = client.get("/api/courses/course-1/materials/material-1/download")
    assignment = client.post("/api/courses/course-1/assignments", json=NEW_ASSIGNMENT)

    assert client.get("/health").status_code == 200
    assert download.status_code == 200
    assert assignment.status_code == 201
    assert set(only_supabase_is_up) == {"example.supabase.co"}  # backend-ai is never needed


@pytest.mark.parametrize("error", [httpx.ConnectError(SECRET), httpx.ReadTimeout(SECRET)])
def test_unhandled_connection_failure_returns_clean_503(client, broken_route, error):
    response = client.get(broken_route(error))

    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}


def test_unexpected_error_returns_clean_500(client, broken_route):
    response = client.get(broken_route(RuntimeError(SECRET)))

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}


def test_missing_configuration_does_not_reveal_setting_names(client, logged_in, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)

    response = client.post("/api/courses/course-1/assignments", json=NEW_ASSIGNMENT)

    assert response.status_code == 503
    assert "SUPABASE" not in response.text and ".env" not in response.text

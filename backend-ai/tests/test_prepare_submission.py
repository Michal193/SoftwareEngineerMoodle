import io
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import auth_client, submission_repository
from app.main import app
from app.services import submission_service

client = TestClient(app)
AUTH = {"Authorization": "Bearer test-token"}


def url(submission_id="demo-1"):
    return f"/api/ai/submissions/{submission_id}/prepare"


REAL_GET_PROFILE = auth_client.get_profile


def login_as(monkeypatch, user, role="teaching_assistant", status="active"):
    monkeypatch.setattr(auth_client, "get_user", lambda token: user)
    monkeypatch.setattr(auth_client, "get_profile",
                        lambda token, user_id: {"role": role, "status": status})


@pytest.fixture(autouse=True)
def mock_submissions(monkeypatch):
    monkeypatch.setenv("SUBMISSIONS_MOCK", "true")
    login_as(monkeypatch, {"id": "user-1"})


def test_reviewer_prepares_a_submission():
    response = client.post(url(), headers=AUTH)

    assert response.status_code == 200
    body = response.json()
    assert body["fileName"] == "answer.txt"
    assert body["status"] == "ready"
    assert body["characters"] > 0
    assert "text" not in body


def test_no_token_is_rejected():
    assert client.post(url()).status_code == 401


def test_invalid_token_is_rejected(monkeypatch):
    login_as(monkeypatch, None)

    assert client.post(url(), headers=AUTH).status_code == 401


def test_student_is_rejected_even_with_fake_user_metadata(monkeypatch):
    login_as(monkeypatch, {"id": "user-1", "app_metadata": {"role": "lecturer"},
                           "user_metadata": {"role": "lecturer"}}, role="student")

    assert client.post(url(), headers=AUTH).status_code == 403


@pytest.mark.parametrize("role", ["teaching_assistant", "lecturer", "admin"])
def test_staff_roles_from_core_are_allowed(monkeypatch, role):
    login_as(monkeypatch, {"id": "user-1"}, role=role)

    assert client.post(url(), headers=AUTH).status_code == 200


def test_blocked_staff_is_rejected(monkeypatch):
    login_as(monkeypatch, {"id": "user-1"}, role="lecturer", status="blocked")

    assert client.post(url(), headers=AUTH).status_code == 403


def test_user_without_profile_is_rejected(monkeypatch):
    monkeypatch.setattr(auth_client, "get_profile", lambda token, user_id: None)

    assert client.post(url(), headers=AUTH).status_code == 403


def test_role_lookup_failure_fails_closed(monkeypatch):
    def fail(token, user_id):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(auth_client, "get_profile", fail)

    assert client.post(url(), headers=AUTH).status_code == 502


def test_profile_is_read_with_the_users_own_token(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    seen = {}

    def fake_get(address, headers, timeout):
        seen.update(address=address, headers=headers)
        return httpx.Response(200, json=[{"role": "lecturer", "status": "active"}],
                              request=httpx.Request("GET", address))

    monkeypatch.setattr(auth_client.httpx, "get", fake_get)

    assert REAL_GET_PROFILE("user-token", "user-1") == {"role": "lecturer", "status": "active"}
    assert seen["address"].endswith("/rest/v1/profiles?select=role,status&id=eq.user-1")
    assert seen["headers"] == {"apikey": "anon-key", "Authorization": "Bearer user-token"}


def test_unknown_submission():
    assert client.post(url("nope"), headers=AUTH).status_code == 404


def test_unsupported_file():
    assert client.post(url("demo-image"), headers=AUTH).status_code == 415


def test_bad_submission_id():
    assert client.post(url("a_b"), headers=AUTH).status_code == 422


def test_courses_service_down(monkeypatch):
    monkeypatch.setenv("SUBMISSIONS_MOCK", "false")

    def fail(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(submission_repository.httpx, "get", fail)

    assert client.post(url(), headers=AUTH).status_code == 502


def test_docx_text_is_extracted():
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           "<w:body><w:p><w:r><w:t>My answer</w:t></w:r></w:p></w:body></w:document>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)

    assert submission_service.extract_text("work.docx", buffer.getvalue()) == "My answer"


@pytest.mark.parametrize("name, content", [("a.txt", b"   "), ("a.pdf", b"not a pdf"), ("a.docx", b"not a zip")])
def test_empty_or_damaged_file(name, content):
    with pytest.raises(submission_service.UnreadableFile):
        submission_service.extract_text(name, content)


def test_too_large_file():
    with pytest.raises(submission_service.FileTooLarge):
        submission_service.extract_text("a.txt", b"x" * (submission_service.MAX_FILE_BYTES + 1))

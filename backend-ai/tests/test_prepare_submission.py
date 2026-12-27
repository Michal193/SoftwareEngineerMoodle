import io
import uuid
import zipfile
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import submission_repository as repository
from app.data import supabase_client
from app.main import app
from app.services import submission_service

client = TestClient(app)
AUTH = {"Authorization": "Bearer test-token"}
USER_ID = uuid.uuid4()
SIGNED = "https://example.supabase.co/storage/v1/object/sign/submissions/a.txt?token=x"


def url(submission_id="demo-1"):
    return f"/api/ai/submissions/{submission_id}/prepare"


def login_as(monkeypatch, user_id=USER_ID, rows=None, role="teaching_assistant", status="active"):
    async def verified(token):
        return user_id

    seen = {}

    def select(table, token, params):
        seen.update(table=table, token=token, params=params)
        return [{"role": role, "status": status}] if rows is None else rows

    monkeypatch.setattr(supabase_client, "verified_user_id", verified)
    monkeypatch.setattr(supabase_client, "select_as_user", select)
    return seen


@pytest.fixture(autouse=True)
def mock_submissions(monkeypatch):
    monkeypatch.setenv("SUBMISSIONS_MOCK", "true")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    login_as(monkeypatch)


def test_reviewer_prepares_a_submission():
    response = client.post(url(), headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert body["fileName"] == "answer.txt"
    assert body["status"] == "ready"
    assert "text" not in body


def test_no_token_is_rejected():
    assert client.post(url()).status_code == 401


def test_invalid_token_is_rejected(monkeypatch):
    login_as(monkeypatch, user_id=None)
    assert client.post(url(), headers=AUTH).status_code == 401


@pytest.mark.parametrize("role", ["student", "admin"])
def test_non_teaching_roles_are_rejected(monkeypatch, role):
    login_as(monkeypatch, role=role)
    assert client.post(url(), headers=AUTH).status_code == 403


@pytest.mark.parametrize("role", ["teaching_assistant", "lecturer"])
def test_staff_roles_from_core_are_allowed(monkeypatch, role):
    login_as(monkeypatch, role=role)
    assert client.post(url(), headers=AUTH).status_code == 200


def test_blocked_staff_is_rejected(monkeypatch):
    login_as(monkeypatch, role="lecturer", status="blocked")
    assert client.post(url(), headers=AUTH).status_code == 403


def test_user_without_profile_is_rejected(monkeypatch):
    login_as(monkeypatch, rows=[])
    assert client.post(url(), headers=AUTH).status_code == 403


def test_profile_is_read_with_the_users_own_token(monkeypatch):
    seen = login_as(monkeypatch)
    client.post(url(), headers=AUTH)
    assert seen["table"] == "profiles"
    assert seen["token"] == "test-token"
    assert seen["params"]["id"] == f"eq.{USER_ID}"


@pytest.mark.parametrize("core_status, expected", [(401, 401), (403, 403)])
def test_profile_lookup_refusal_keeps_its_meaning(monkeypatch, core_status, expected):
    def refuse(*args):
        request = httpx.Request("GET", "https://example.supabase.co/rest/v1/profiles")
        raise httpx.HTTPStatusError(
            "refused", request=request, response=httpx.Response(core_status, request=request)
        )

    monkeypatch.setattr(supabase_client, "select_as_user", refuse)
    assert client.post(url(), headers=AUTH).status_code == expected


def test_role_lookup_failure_fails_closed(monkeypatch):
    def fail(*args):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(supabase_client, "select_as_user", fail)
    assert client.post(url(), headers=AUTH).status_code == 502


def test_unknown_submission():
    assert client.post(url("nope"), headers=AUTH).status_code == 404


def test_unsupported_file():
    assert client.post(url("demo-image"), headers=AUTH).status_code == 415


def test_bad_submission_id():
    assert client.post(url("a_b"), headers=AUTH).status_code == 422


# --- SUBMISSIONS_MOCK=false: the contract with backend-courses ---

def courses(monkeypatch, status=200, body=None, storage_status=200, content=b"real answer",
            download_url=SIGNED):
    monkeypatch.setenv("SUBMISSIONS_MOCK", "false")
    calls = []

    def fake_get(address, headers, timeout):
        calls.append(("courses", address, headers))
        answer = body if body is not None else {
            "download_url": download_url, "file_name": "work.txt", "expires_in": 300}
        return httpx.Response(status, json=answer, request=httpx.Request("GET", address))

    @contextmanager
    def fake_stream(method, address, **kwargs):
        calls.append(("storage", address, kwargs))
        yield httpx.Response(storage_status, content=content, request=httpx.Request(method, address))

    monkeypatch.setattr(repository.httpx, "get", fake_get)
    monkeypatch.setattr(repository.httpx, "stream", fake_stream)
    return calls


def test_downloads_through_the_signed_url(monkeypatch):
    calls = courses(monkeypatch)
    response = client.post(url("sub-1"), headers=AUTH)
    assert response.status_code == 200
    assert response.json()["fileName"] == "work.txt"
    assert calls[0][1].endswith("/api/courses/submissions/sub-1/download")
    assert calls[0][2] == {"Authorization": "Bearer test-token"}


def test_user_token_is_not_sent_to_storage(monkeypatch):
    calls = courses(monkeypatch)
    client.post(url("sub-1"), headers=AUTH)
    assert "headers" not in calls[1][2]
    assert calls[1][2]["follow_redirects"] is False


@pytest.mark.parametrize("from_courses, expected", [
    (401, 401), (403, 403), (404, 404), (500, 502), (503, 503),
])
def test_courses_errors(monkeypatch, from_courses, expected):
    calls = courses(monkeypatch, status=from_courses, body={"detail": "x"})
    assert client.post(url("sub-1"), headers=AUTH).status_code == expected
    assert [call[0] for call in calls] == ["courses"]


@pytest.mark.parametrize("storage_status, content, expected", [
    (404, b"", 404),
    (400, b'{"error":"not_found"}', 404),
    (400, b'{"error":"InvalidJWT"}', 502),
    (302, b"", 502),
    (500, b"", 502),
])
def test_storage_errors(monkeypatch, storage_status, content, expected):
    courses(monkeypatch, storage_status=storage_status, content=content)
    assert client.post(url("sub-1"), headers=AUTH).status_code == expected


def test_submission_without_a_file(monkeypatch):
    courses(monkeypatch, download_url=None)
    response = client.post(url("sub-1"), headers=AUTH)
    assert response.status_code == 404
    assert response.json()["detail"] == "The submission has no file"


@pytest.mark.parametrize("bad_url", [
    "https://evil.example/storage/v1/object/sign/a",
    "http://example.supabase.co/storage/v1/object/sign/a",
    "https://example.supabase.co/rest/v1/profiles",
    "http://169.254.169.254/latest",
])
def test_untrusted_download_url_is_never_fetched(monkeypatch, bad_url):
    calls = courses(monkeypatch, download_url=bad_url)
    assert client.post(url("sub-1"), headers=AUTH).status_code == 502
    assert [call[0] for call in calls] == ["courses"]


def test_malformed_courses_answer(monkeypatch):
    courses(monkeypatch, body={"unexpected": True})
    assert client.post(url("sub-1"), headers=AUTH).status_code == 502


def test_download_stops_at_the_size_limit(monkeypatch):
    courses(monkeypatch, content=b"x" * (repository.MAX_FILE_BYTES + 1))
    assert client.post(url("sub-1"), headers=AUTH).status_code == 413


def test_courses_service_down(monkeypatch):
    monkeypatch.setenv("SUBMISSIONS_MOCK", "false")

    def fail(*args, **kwargs):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(repository.httpx, "get", fail)
    assert client.post(url(), headers=AUTH).status_code == 502


# --- text extraction ---

def make_docx(text):
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml.encode("utf-8"))
    return buffer.getvalue()


def make_pdf(text):
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n"
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % xref
    return bytes(out)


@pytest.mark.parametrize("name, content, expected", [
    ("work.txt", "My answer".encode(), "My answer"),
    ("work.txt", "תשובה שלי".encode("utf-8-sig"), "תשובה שלי"),
    ("work.docx", make_docx("My answer"), "My answer"),
    ("work.docx", make_docx("תשובה"), "תשובה"),
    ("work.pdf", make_pdf("My answer"), "My answer"),
    ("WORK.PDF", make_pdf("My answer"), "My answer"),
], ids=["txt", "txt-hebrew-bom", "docx", "docx-hebrew", "pdf", "pdf-uppercase"])
def test_text_is_extracted(name, content, expected):
    assert submission_service.extract_text(name, content) == expected


@pytest.mark.parametrize("name, content", [("a.txt", b"   "), ("a.pdf", b"not a pdf"), ("a.docx", b"not a zip")])
def test_empty_or_damaged_file(name, content):
    with pytest.raises(submission_service.UnreadableFile):
        submission_service.extract_text(name, content)


def test_too_large_file():
    with pytest.raises(submission_service.FileTooLarge):
        submission_service.extract_text("a.txt", b"x" * (submission_service.MAX_FILE_BYTES + 1))

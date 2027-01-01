"""Task 146 (US 83): security and integration tests of the automated review.

test_prepare_submission.py tests each rule on its own. Here the real chain runs
(route -> service -> data) and only the network is faked. Checked: nothing private
leaves the server, edge cases (empty file, server errors) and that nothing is changed.

These tests cover the preparation step; the AI step is in test_analyze_submission.py.
"""
import uuid
from contextlib import contextmanager

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import submission_repository as repository
from app.data import supabase_client
from app.main import app
from app.services import submission_service
from app.services.anonymization_service import build_ai_review_input
from tests.test_prepare_submission import make_docx, make_pdf

client = TestClient(app, raise_server_exceptions=False)
TOKEN = "secret-user-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
URL = "/api/ai/submissions/sub-1/prepare"
SIGNED = "https://example.supabase.co/storage/v1/object/sign/submissions/a.txt?token=signed-secret"

PERSONAL = ["Dana Levi", "123456789", "dana.levi@example.com", "050-1234567"]
ANSWER = "Dana Levi, ID 123456789, dana.levi@example.com, 050-1234567\nA stack is last in, first out."


class Fakes:
    """What the other services answer. Change a field to simulate a problem."""

    def __init__(self):
        self.role = "teaching_assistant"
        self.file_name = "work.txt"
        self.content = ANSWER.encode()
        self.courses_status = 200
        self.courses_body = None
        self.courses_error = None
        self.storage_error = None
        self.calls = []

    def courses_get(self, address, headers, timeout):
        self.calls.append("courses")
        if self.courses_error:
            raise self.courses_error
        body = self.courses_body or {"download_url": SIGNED, "file_name": self.file_name}
        return httpx.Response(self.courses_status, json=body, request=httpx.Request("GET", address))

    @contextmanager
    def storage_stream(self, method, address, **kwargs):
        self.calls.append("storage")
        if self.storage_error:
            raise self.storage_error
        yield httpx.Response(200, content=self.content, request=httpx.Request(method, address))


@pytest.fixture
def fakes(monkeypatch):
    fake = Fakes()

    async def verified(token):
        return uuid.uuid4()

    def no_writes(*args, **kwargs):
        raise AssertionError("preparing a submission must not write or send anything")

    monkeypatch.setenv("SUBMISSIONS_MOCK", "false")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(supabase_client, "verified_user_id", verified)
    monkeypatch.setattr(supabase_client, "select_as_user",
                        lambda *args: [{"role": fake.role, "status": "active"}])
    monkeypatch.setattr(repository.httpx, "get", fake.courses_get)
    monkeypatch.setattr(repository.httpx, "stream", fake.storage_stream)
    # "httpx" is one shared module: this also blocks a POST from any other layer.
    monkeypatch.setattr(httpx, "post", no_writes)
    monkeypatch.setattr(httpx, "patch", no_writes)
    return fake


def assert_nothing_private(response):
    for secret in [*PERSONAL, "last in, first out", TOKEN, "signed-secret", "example.supabase.co"]:
        assert secret not in response.text


def test_answer_has_no_file_text_token_or_download_link(fakes):
    response = client.post(URL, headers=AUTH)

    assert response.status_code == 200
    assert set(response.json()) == {"submissionId", "fileName", "characters", "status"}
    assert_nothing_private(response)


def test_student_never_reaches_the_file(fakes):
    fakes.role = "student"

    response = client.post(URL, headers=AUTH)

    assert response.status_code == 403
    assert fakes.calls == []
    assert_nothing_private(response)


def test_downloaded_file_is_anonymized_before_the_ai(fakes):
    """The future AI step must get only these three fields, without personal details."""
    file_name, content = repository.get_submission_file("sub-1", TOKEN)
    text = submission_service.extract_text(file_name, content)

    ai_input = build_ai_review_input(text, "Explain a stack.", "Correct definition.", ["Dana Levi", "123456789"])

    assert set(ai_input) == {"submission_text", "instructions", "criteria"}
    for detail in PERSONAL:
        assert detail not in ai_input["submission_text"]
    assert "A stack is last in, first out." in ai_input["submission_text"]


@pytest.mark.parametrize("file_name, content", [
    ("empty.txt", b""),
    ("spaces.txt", b"  \n\t "),
    ("empty.docx", make_docx("")),
    ("empty.pdf", make_pdf("")),
], ids=["no-bytes", "only-spaces", "docx-without-text", "pdf-without-text"])
def test_empty_file_gives_a_clear_error(fakes, file_name, content):
    fakes.file_name, fakes.content = file_name, content

    response = client.post(URL, headers=AUTH)

    assert response.status_code == 422
    assert response.json()["detail"] == "The file is empty or cannot be read"


@pytest.mark.parametrize("field, problem", [
    ("courses_error", httpx.ReadTimeout("internal-detail")),
    ("courses_error", httpx.ConnectError("internal-detail")),
    ("storage_error", httpx.ReadTimeout("internal-detail")),
    ("storage_error", httpx.ConnectError("internal-detail")),
], ids=["courses-timeout", "courses-down", "storage-timeout", "storage-down"])
def test_network_problem_gives_502_without_details(fakes, field, problem):
    setattr(fakes, field, problem)

    response = client.post(URL, headers=AUTH)

    assert response.status_code == 502
    assert response.json() == {"detail": "Failed to retrieve the submission"}


def test_server_error_of_courses_is_not_passed_to_the_browser(fakes):
    fakes.courses_status = 500
    fakes.courses_body = {"detail": f"internal-detail {TOKEN} {SIGNED}"}

    response = client.post(URL, headers=AUTH)

    assert response.status_code == 502
    assert "internal-detail" not in response.text
    assert_nothing_private(response)
    assert fakes.calls == ["courses"]

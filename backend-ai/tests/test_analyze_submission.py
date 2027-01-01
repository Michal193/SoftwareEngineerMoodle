"""Task 286 (US 83): the AI review of a submission. Only the network is faked."""
import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import feedback_repository, submission_repository, supabase_client
from app.main import app
from app.services import ai_service

client = TestClient(app, raise_server_exceptions=False)
AUTH = {"Authorization": "Bearer user-token"}
URL = "/api/ai/submissions/sub-1/analyze"
BODY = {"course_id": "c1", "assignment_id": "a1"}
STUDENT_ID = str(uuid.uuid4())
STORAGE = "https://example.supabase.co/storage/v1/object/sign/"


class Fakes:
    """What the other services answer. Change a field to simulate a problem."""

    def __init__(self):
        self.role = "teaching_assistant"
        self.courses_status = 200
        self.listed_id = "sub-1"
        self.file_name = "work.txt"
        self.criteria = "Correctness: 100 points"
        self.existing = []
        self.ai_answer = {"summary": "summary text", "comments": [{"section": "A", "comment": "fix"}],
                          "suggested_score": 80}
        self.ai_error = None
        self.ai_input = None
        self.saved = []

    def courses_get(self, address, headers, timeout):
        if address.endswith("/assignments/a1/submissions"):
            body = [{"id": self.listed_id, "student_id": STUDENT_ID, "student_name": "Dana Levi"}]
        elif address.endswith("/assignments/a1"):
            body = {"instructions": f"Explain a stack {STUDENT_ID}",
                    "guidelines_file_name": "rules.txt" if self.criteria else None}
        elif address.endswith("/guidelines/download"):
            body = {"file_name": "rules.txt", "download_url": STORAGE + "course-materials/rules.txt"}
        elif address.endswith("/submissions/sub-1/download"):
            body = {"file_name": self.file_name, "download_url": STORAGE + "submissions/work.txt"}
        else:
            raise AssertionError(address)
        return httpx.Response(self.courses_status, json=body, request=httpx.Request("GET", address))

    def download(self, address):
        if address.endswith("rules.txt"):
            return f"{self.criteria} {STUDENT_ID}".encode() if self.criteria else b""
        return f"{STUDENT_ID} Dana Levi, dana@example.com\nA stack is last in, first out.".encode()

    async def ai(self, instruction, *, json_schema=None, source=None):
        self.ai_input = source
        if self.ai_error:
            raise self.ai_error
        return json.dumps(self.ai_answer)

    def insert(self, token, row):
        self.saved.append(row)
        return [{**row, "id": 7, "status": "pending"}]


@pytest.fixture
def fakes(monkeypatch):
    fake = Fakes()

    async def verified(token):
        return uuid.uuid4()

    monkeypatch.setenv("SUBMISSIONS_MOCK", "false")
    monkeypatch.setattr(supabase_client, "verified_user_id", verified)
    monkeypatch.setattr(supabase_client, "select_as_user",
                        lambda *args: [{"role": fake.role, "status": "active"}])
    monkeypatch.setattr(submission_repository.httpx, "get", fake.courses_get)
    monkeypatch.setattr(submission_repository, "_download", fake.download)
    monkeypatch.setattr(ai_service, "generate_text", fake.ai)
    monkeypatch.setattr(feedback_repository, "list_feedback", lambda *args: fake.existing)
    monkeypatch.setattr(feedback_repository, "is_course_staff", lambda *args: True)
    monkeypatch.setattr(feedback_repository, "insert_feedback", fake.insert)
    return fake


def test_saves_a_pending_draft_with_a_suggested_score(fakes):
    response = client.post(URL, headers=AUTH, json=BODY)

    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert response.json()["suggestedScore"] == 80
    assert fakes.saved[0]["student_id"] == STUDENT_ID
    assert fakes.saved[0]["feedback_text"] == "summary text\n- A: fix"


def test_ai_gets_the_three_inputs_without_the_student_identity(fakes):
    client.post(URL, headers=AUTH, json=BODY)

    sent = json.loads(fakes.ai_input)
    assert set(sent) == {"submission_text", "instructions", "criteria"}
    for private in ("Dana", "Levi", "dana@example.com", STUDENT_ID):
        assert private not in fakes.ai_input


def test_no_criteria_means_no_score(fakes):
    fakes.criteria = ""

    response = client.post(URL, headers=AUTH, json=BODY)

    assert response.status_code == 201
    assert response.json()["suggestedScore"] is None


def test_needs_a_token(fakes):
    assert client.post(URL, json=BODY).status_code == 401
    assert fakes.saved == []


@pytest.mark.parametrize("change, status", [
    ({"role": "student"}, 403),
    ({"courses_status": 403}, 403),
    ({"listed_id": "another"}, 404),
    ({"existing": [{"id": 1}]}, 409),
    ({"file_name": "photo.png"}, 415),
    ({"ai_error": httpx.ReadTimeout("slow")}, 504),
    ({"ai_error": ValueError("bad")}, 502),
    ({"ai_error": RuntimeError("GOOGLE_AI_KEY is missing")}, 503),
    ({"ai_answer": {"summary": " ", "comments": []}}, 502),
])
def test_failures_save_nothing(fakes, change, status):
    vars(fakes).update(change)

    response = client.post(URL, headers=AUTH, json=BODY)

    assert response.status_code == status
    assert fakes.saved == []


@pytest.mark.parametrize("body", [{}, {"course_id": "../x", "assignment_id": "a1"}])
def test_rejects_a_bad_body(fakes, body):
    assert client.post(URL, headers=AUTH, json=body).status_code == 422

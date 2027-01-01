"""AB#272: opening a quiz, saving a draft, submitting once, and 100 students at the same time."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_student
from app.data import quiz_taking_repository, supabase_client
from app.main import app
from app.services import authorization_service

URL = "/api/courses/course-1/quizzes/quiz-1"
QUESTIONS = [
    {"id": f"q{n}", "position": n, "question_text": f"שאלה {n}", "options": [
        {"id": f"q{n}a", "position": 1, "option_text": "כן"},
        {"id": f"q{n}b", "position": 2, "option_text": "לא"},
    ]} for n in (1, 2, 3)
]
QUIZ = {
    "id": "quiz-1", "course_id": "course-1", "title": "בוחן 1",
    "opens_at": "2027-01-10T08:00:00Z", "closes_at": "2027-01-10T09:00:00Z",
    "status": "in_progress", "started_at": "2027-01-10T08:05:00Z", "submitted_at": None,
    "answers": {"q1": "q1a"}, "questions": QUESTIONS,
}
RECEIPT = {
    "submission_id": "s1", "quiz_id": "quiz-1", "submitted_at": "2027-01-10T08:30:00Z",
    "answered_count": 2, "question_count": 3,
}
CALLS = [("GET", "/take", None), ("PUT", "/answers", {"answers": {}}), ("POST", "/submit", {"answers": {}})]


@pytest.fixture
def client():
    app.dependency_overrides[get_current_student] = lambda: authorization_service.StudentPrincipal(
        "student-1", "student-token"
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def supabase(monkeypatch):
    """A fake Supabase. `reply` is the answer of the SQL functions; `member` is the course membership."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    state = {"reply": (200, QUIZ), "member": [{"course_id": "course-1"}], "calls": []}

    def handle(request):
        state["calls"].append(
            (request.url.path.rsplit("/", 1)[-1], json.loads(request.content), request.headers["Authorization"])
        )
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        status, body = state["reply"]
        return httpx.Response(status, json=body)

    monkeypatch.setattr(quiz_taking_repository, "_client", httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: state["member"])
    return state


def refused(message, code="P0001"):
    return (403 if code == "42501" else 400, {"code": code, "message": message})


def test_take_returns_the_questions_and_the_saved_draft(client, supabase):
    response = client.get(f"{URL}/take")

    assert response.status_code == 200
    assert response.json()["answers"] == {"q1": "q1a"}
    assert [question["id"] for question in response.json()["questions"]] == ["q1", "q2", "q3"]
    assert supabase["calls"] == [
        ("take_quiz", {"p_course_id": "course-1", "p_quiz_id": "quiz-1"}, "Bearer student-token")
    ]


def test_the_correct_answer_never_reaches_the_student(client, supabase):
    leaking = [{**q, "options": [{**o, "is_correct": True} for o in q["options"]]} for q in QUESTIONS]
    supabase["reply"] = (200, {**QUIZ, "questions": leaking})

    assert "is_correct" not in client.get(f"{URL}/take").text


def test_save_and_change_a_draft(client, supabase):
    supabase["reply"] = (200, {"saved_at": "2027-01-10T08:10:00Z", "answered_count": 1})

    for option in ("q1a", "q1b"):
        response = client.put(f"{URL}/answers", json={"answers": {"q1": option}})
        assert response.status_code == 200
        assert response.json()["answered_count"] == 1
    assert [call[1]["p_answers"] for call in supabase["calls"]] == [{"q1": "q1a"}, {"q1": "q1b"}]


def test_submit_returns_a_receipt(client, supabase):
    supabase["reply"] = (200, RECEIPT)

    response = client.post(f"{URL}/submit", json={"answers": {"q1": "q1a", "q2": "q2b"}})

    assert response.status_code == 200
    assert response.json() == RECEIPT
    assert supabase["calls"][0][0] == "submit_quiz"


def test_the_student_comes_only_from_the_token(client, supabase):
    supabase["reply"] = (200, RECEIPT)

    client.post(f"{URL}/submit?student_id=other", json={"answers": {}, "student_id": "other"})

    name, params, authorization = supabase["calls"][0]
    assert "other" not in json.dumps(params)
    assert authorization == "Bearer student-token"


@pytest.mark.parametrize("message, code, status", [
    ("Student is not enrolled in this course", "42501", 403),
    ("Quiz is not published", "P0001", 403),
    ("Quiz is not open now", "P0001", 409),
    ("Quiz was already submitted", "P0001", 409),
    ("Answer does not belong to this quiz", "P0001", 422),
    ("something else", "P0001", 502),
])
@pytest.mark.parametrize("method, path, body", CALLS)
def test_refusals_of_the_database(client, supabase, method, path, body, message, code, status):
    supabase["reply"] = refused(message, code)

    response = client.request(method, URL + path, json=body)

    assert response.status_code == status
    if status != 502:
        assert response.json()["detail"] == message


@pytest.mark.parametrize("body", [{}, {"answers": None}, {"answers": ["q1a"]}, {"answers": {"q1": None}}])
def test_malformed_answers_are_rejected(client, supabase, body):
    assert client.put(f"{URL}/answers", json=body).status_code == 422
    assert supabase["calls"] == []


@pytest.mark.parametrize("method, path, body", CALLS)
def test_only_enrolled_students(client, supabase, method, path, body):
    supabase["member"] = []

    assert client.request(method, URL + path, json=body).status_code == 403
    assert supabase["calls"] == []


@pytest.mark.parametrize("method, path, body", CALLS)
def test_login_is_required(supabase, method, path, body):
    assert TestClient(app).request(method, URL + path, json=body).status_code == 401


@pytest.mark.parametrize("method, path, body", CALLS)
def test_closed_when_the_login_provider_is_not_configured(monkeypatch, method, path, body):
    monkeypatch.delenv("SUPABASE_URL", raising=False)

    response = TestClient(app).request(method, URL + path, json=body, headers={"Authorization": "Bearer t"})

    assert response.status_code == 503


def test_closed_when_enrollment_cannot_be_checked(client, supabase, monkeypatch):
    def unavailable(*_):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(supabase_client, "select_as_user", unavailable)

    assert client.get(f"{URL}/take").status_code == 503


@pytest.mark.parametrize("reply", [
    httpx.ReadTimeout("slow"), (500, {"message": "secret"}), (200, ["unexpected"]),
])
def test_supabase_failure_is_not_reported_as_saved(client, supabase, reply):
    supabase["reply"] = reply

    response = client.put(f"{URL}/answers", json={"answers": {"q1": "q1a"}})

    assert response.status_code == 502
    assert "secret" not in response.text


def test_100_students_at_the_same_time_lose_no_answers(supabase, monkeypatch):
    """Every student saves twice and submits. The fake keeps one row per student, like UNIQUE does."""
    saved, submitted, lock = {}, [], threading.Lock()

    def handle(request):
        student = request.headers["Authorization"].removeprefix("Bearer token-")
        answers = json.loads(request.content)["p_answers"]
        with lock:
            saved.setdefault(student, {}).update(answers)
            if request.url.path.endswith("submit_quiz"):
                submitted.append(student)
                return httpx.Response(200, json=RECEIPT)
        return httpx.Response(200, json={"saved_at": "2027-01-10T08:10:00Z", "answered_count": 1})

    monkeypatch.setattr(quiz_taking_repository, "_client", httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda token: token.replace("token", "student"))
    client = TestClient(app)
    everyone_ready = threading.Barrier(100)

    def answer_quiz(n):
        headers = {"Authorization": f"Bearer token-{n}"}
        choice = "ab"[n % 2]
        everyone_ready.wait()
        return [
            client.put(f"{URL}/answers", json={"answers": {"q1": f"q1{choice}"}}, headers=headers).status_code,
            client.put(f"{URL}/answers", json={"answers": {"q2": f"q2{choice}"}}, headers=headers).status_code,
            client.post(f"{URL}/submit", json={"answers": {"q3": f"q3{choice}"}}, headers=headers).status_code,
        ]

    with ThreadPoolExecutor(100) as pool:
        statuses = list(pool.map(answer_quiz, range(100)))

    assert statuses == [[200, 200, 200]] * 100
    assert sorted(submitted, key=int) == [str(n) for n in range(100)]
    assert saved == {
        str(n): {q: q + "ab"[n % 2] for q in ("q1", "q2", "q3")} for n in range(100)
    }

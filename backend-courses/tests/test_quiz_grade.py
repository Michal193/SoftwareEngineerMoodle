"""AB#274: publishing the results and a student's own quiz grade.

The score itself is calculated in SQL: supabase/tests/team1_quiz_grades_test.sql checks it, with
different points per question and with questions that were not answered.
"""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer, get_current_student
from app.data import quiz_taking_repository, supabase_client
from app.main import app
from app.services import authorization_service

GRADE_URL = "/api/courses/course-1/quizzes/quiz-1/grade"
PUBLISH_URL = "/api/courses/course-1/quizzes/quiz-1/results/publish"
GRADE = {"results_published": True, "score": 2.5, "max_score": 7.5, "submitted_at": "2027-01-10T08:30:00Z"}
CALLS = [("GET", GRADE_URL), ("PATCH", PUBLISH_URL)]


@pytest.fixture
def client():
    app.dependency_overrides[get_current_student] = lambda: authorization_service.StudentPrincipal(
        "student-1", "student-token"
    )
    app.dependency_overrides[get_current_lecturer] = lambda: authorization_service.LecturerPrincipal(
        "lecturer-1", "lecturer-token"
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def supabase(monkeypatch):
    """A fake Supabase. `reply` is the answer of the SQL functions; `member` is the course membership."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    state = {"reply": (200, GRADE), "member": [{"course_id": "course-1"}], "calls": []}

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


def test_grade_after_the_results_are_published(client, supabase):
    response = client.get(GRADE_URL)

    assert response.status_code == 200
    assert response.json() == GRADE


@pytest.mark.parametrize("reply", [
    {"results_published": False},
    {**GRADE, "results_published": False, "is_correct": True},  # also if the database sends too much
])
def test_no_score_before_the_results_are_published(client, supabase, reply):
    supabase["reply"] = (200, reply)

    response = client.get(GRADE_URL)

    assert response.status_code == 200
    assert response.json() == {"results_published": False, "message": "התוצאות טרם פורסמו"}


def test_a_student_cannot_ask_for_the_grade_of_another(client, supabase):
    client.get(f"{GRADE_URL}?student_id=other")

    assert supabase["calls"] == [
        ("get_my_quiz_grade", {"p_course_id": "course-1", "p_quiz_id": "quiz-1"}, "Bearer student-token")
    ]


def test_lecturer_publishes_the_results(client, supabase):
    supabase["reply"] = (200, {
        "id": "quiz-1", "results_published": True, "results_published_at": "2027-01-10T10:00:00Z",
    })

    response = client.patch(PUBLISH_URL)

    assert response.status_code == 200
    assert response.json()["results_published"] is True
    assert supabase["calls"][0][0] == "publish_quiz_results"
    assert supabase["calls"][0][2] == "Bearer lecturer-token"


@pytest.mark.parametrize("message, code, status", [
    ("No submitted quiz", "P0001", 404),
    ("Quiz not found", "P0001", 404),
    ("Quiz has not closed yet", "P0001", 409),
    ("Only course staff can publish results", "42501", 403),
    ("something else", "P0001", 502),
])
@pytest.mark.parametrize("method, url", CALLS)
def test_refusals_of_the_database(client, supabase, method, url, message, code, status):
    supabase["reply"] = (400, {"code": code, "message": message})

    assert client.request(method, url).status_code == status


@pytest.mark.parametrize("method, url", CALLS)
def test_only_members_of_the_course(client, supabase, method, url):
    supabase["member"] = []

    assert client.request(method, url).status_code == 403
    assert supabase["calls"] == []


@pytest.mark.parametrize("method, url", CALLS)
def test_login_is_required(supabase, method, url):
    assert TestClient(app).request(method, url).status_code == 401


@pytest.mark.parametrize("method, url", CALLS)
def test_closed_when_the_login_provider_is_not_configured(monkeypatch, method, url):
    monkeypatch.delenv("SUPABASE_URL", raising=False)

    assert TestClient(app).request(method, url, headers={"Authorization": "Bearer t"}).status_code == 503


@pytest.mark.parametrize("method, url", CALLS)
def test_supabase_failure(client, supabase, method, url):
    supabase["reply"] = httpx.ReadTimeout("slow")

    assert client.request(method, url).status_code == 502

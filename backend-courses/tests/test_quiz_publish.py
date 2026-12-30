"""AB#270: publishing a quiz, the student list and the availability window."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer, get_current_user
from app.data import quiz_publish_repository, supabase_client
from app.main import app
from app.services import authorization_service, courses_service, quiz_publish_service

URL = "/api/courses/course-1/quizzes/quiz-1/publish"
LIST_URL = "/api/courses/course-1/quizzes/published"
WINDOW = {"opens_at": "2027-01-10T08:00:00Z", "closes_at": "2027-01-10T09:00:00Z"}
QUIZ = {
    "id": "quiz-1", "course_id": "course-1", "title": "בוחן 1", "created_by": "lecturer-1",
    "is_published": True, "published_at": "2027-01-01T08:00:00+00:00", **WINDOW,
}
STUDENT = authorization_service.StudentPrincipal("student-1", "student-token")


@pytest.fixture
def client():
    app.dependency_overrides[get_current_lecturer] = lambda: authorization_service.LecturerPrincipal(
        "lecturer-1", "lecturer-token"
    )
    app.dependency_overrides[get_current_user] = lambda: authorization_service.UserPrincipal(
        "student-1", "student-token"
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def supabase(monkeypatch):
    """A fake Supabase. `reply` is the answer of the SQL functions; `member` is the course membership."""
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    state = {"reply": httpx.Response(200, json=QUIZ), "member": [{"course_id": "course-1"}], "calls": []}

    def fake_post(url, **kwargs):
        state["calls"].append((url.rsplit("/", 1)[-1], kwargs["json"], kwargs["headers"]["Authorization"]))
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        state["reply"].request = httpx.Request("POST", url)
        return state["reply"]

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: state["member"])
    return state


def refused(message, code="P0001"):
    return httpx.Response(403 if code == "42501" else 400, json={"code": code, "message": message})


def test_lecturer_publishes_a_quiz(client, supabase):
    response = client.patch(URL, json=WINDOW)

    assert response.status_code == 200
    assert response.json()["is_published"] is True
    assert response.json()["opens_at"] == WINDOW["opens_at"]
    assert supabase["calls"] == [("publish_quiz", {
        "p_course_id": "course-1", "p_quiz_id": "quiz-1",
        "p_opens_at": "2027-01-10T08:00:00+00:00", "p_closes_at": "2027-01-10T09:00:00+00:00",
    }, "Bearer lecturer-token")]


@pytest.mark.parametrize("body", [
    {},
    {"opens_at": WINDOW["opens_at"]},
    {"opens_at": None, "closes_at": WINDOW["closes_at"]},
    {"opens_at": "tomorrow", "closes_at": WINDOW["closes_at"]},
    {"opens_at": "2027-01-10T08:00:00", "closes_at": "2027-01-10T09:00:00"},  # no timezone
])
def test_missing_or_invalid_dates_are_rejected(client, supabase, body):
    assert client.patch(URL, json=body).status_code == 422
    assert supabase["calls"] == []


@pytest.mark.parametrize("closes_at", ["2027-01-10T08:00:00Z", "2027-01-10T07:59:00Z", "2027-01-10T09:00:00+02:00"])
def test_quiz_must_close_after_it_opens(client, supabase, closes_at):
    response = client.patch(URL, json={**WINDOW, "closes_at": closes_at})

    assert response.status_code == 422
    assert response.json()["detail"] == quiz_publish_service.WINDOW_ORDER
    assert supabase["calls"] == []


@pytest.mark.parametrize("message, status, detail", [
    ("Quiz not found", 404, "Quiz not found"),
    ("Quiz must close after it opens", 422, quiz_publish_service.WINDOW_ORDER),
    ("Quiz closing time has passed", 422, quiz_publish_service.WINDOW_PASSED),
    ("Quiz has no valid questions", 422, quiz_publish_service.INVALID_QUESTIONS),
    ("something new", 502, "Supabase request failed"),
])
def test_refusals_of_the_database_are_explained(client, supabase, message, status, detail):
    supabase["reply"] = refused(message)
    response = client.patch(URL, json=WINDOW)
    assert (response.status_code, response.json()["detail"]) == (status, detail)


def test_lecturer_of_another_course_cannot_publish(client, supabase):
    supabase["member"] = []
    assert client.patch(URL, json=WINDOW).status_code == 403
    assert supabase["calls"] == []

    supabase["member"] = [{"course_id": "course-1"}]  # the database still has the last word
    supabase["reply"] = refused("Only course staff can publish a quiz", "42501")
    assert client.patch(URL, json=WINDOW).status_code == 403


def test_member_lists_published_quizzes_without_answers(client, supabase):
    row = {"id": "quiz-1", "course_id": "course-1", "title": "בוחן 1", "status": "open", **WINDOW}
    supabase["reply"] = httpx.Response(200, json=[{**row, "is_correct": True, "questions": []}])

    response = client.get(LIST_URL)

    assert response.status_code == 200
    assert response.json() == [row]
    assert supabase["calls"] == [("list_published_quizzes", {"p_course_id": "course-1"}, "Bearer student-token")]


def test_user_outside_the_course_cannot_list_quizzes(client, supabase):
    supabase["member"] = []
    assert client.get(LIST_URL).status_code == 403
    assert supabase["calls"] == []


@pytest.mark.parametrize("reply", [
    httpx.ConnectError("down"),
    httpx.Response(500, text="broken"),
    httpx.Response(200, text="not json"),
    httpx.Response(200, json="text"),
])
def test_supabase_failures_return_502(client, supabase, reply):
    supabase["reply"] = reply
    assert client.patch(URL, json=WINDOW).status_code == 502
    assert client.get(LIST_URL).status_code == 502


def test_unavailable_course_check_fails_closed(client, supabase, monkeypatch):
    def down(*_):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(supabase_client, "select_as_user", down)
    assert client.patch(URL, json=WINDOW).status_code == 503
    assert client.get(LIST_URL).status_code == 503
    assert supabase["calls"] == []


def test_authentication_is_required(monkeypatch):
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.patch(URL, json=WINDOW).status_code == 401
    assert client.get(LIST_URL).status_code == 401

    monkeypatch.delenv("SUPABASE_URL", raising=False)  # the provider is not configured
    headers = {"Authorization": "Bearer token"}
    assert client.patch(URL, json=WINDOW, headers=headers).status_code == 503
    assert client.get(LIST_URL, headers=headers).status_code == 503


def test_student_account_cannot_publish(monkeypatch):
    app.dependency_overrides.clear()
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda _token: "student-1")
    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: [{"role": "student", "status": "active"}])
    response = TestClient(app).patch(URL, json=WINDOW, headers={"Authorization": "Bearer token"})
    assert response.status_code == 403


def test_open_quiz_is_returned_to_an_enrolled_student(supabase):
    assert quiz_publish_service.require_open_quiz("course-1", "quiz-1", STUDENT) == QUIZ
    assert supabase["calls"] == [
        ("require_open_quiz", {"p_course_id": "course-1", "p_quiz_id": "quiz-1"}, "Bearer student-token")
    ]


@pytest.mark.parametrize("message, code, error", [
    ("Quiz is not published", "P0001", quiz_publish_service.QuizNotPublished),
    ("Quiz is not open now", "P0001", quiz_publish_service.QuizNotOpen),
    ("Student is not enrolled in this course", "42501", courses_service.StudentNotEnrolled),
    ("other", "P0001", quiz_publish_repository.SupabaseResponseError),
])
def test_quiz_cannot_start_before_publishing_or_outside_the_window(supabase, message, code, error):
    supabase["reply"] = refused(message, code)
    with pytest.raises(error):
        quiz_publish_service.require_open_quiz("course-1", "quiz-1", STUDENT)


def test_quiz_cannot_start_without_enrollment(supabase):
    supabase["member"] = []
    with pytest.raises(courses_service.StudentNotEnrolled):
        quiz_publish_service.require_open_quiz("course-1", "quiz-1", STUDENT)
    assert supabase["calls"] == []


def test_published_is_not_read_as_a_quiz_id(client, supabase, monkeypatch):
    """GET /quizzes/{quiz_id} (AB#267) would also match this address."""
    monkeypatch.setattr(courses_service, "get_quiz", lambda *_: pytest.fail("read as a quiz id"))
    supabase["reply"] = httpx.Response(200, json=[])

    response = client.get(LIST_URL)

    assert (response.status_code, response.json()) == (200, [])


def test_staff_list_shows_the_publishing_state(client, monkeypatch):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    row = {**QUIZ, "created_at": "2026-12-30T08:00:00+00:00"}
    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: [row])

    quiz = client.get("/api/courses/course-1/quizzes").json()[0]

    assert (quiz["is_published"], quiz["opens_at"]) == (True, WINDOW["opens_at"])

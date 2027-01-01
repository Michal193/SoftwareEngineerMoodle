import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_current_lecturer
from app.data import supabase_client
from app.main import app
from app.services import authorization_service, courses_service

COURSE_ID = "course-1"
QUIZ_ID = "quiz-1"
TOKEN = "lecturer-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BASE = f"/api/courses/{COURSE_ID}/quizzes"

CREATE_REQUEST = {
    "title": "  Networking basics  ",
    "questions": [
        {
            "question_text": "  Which protocol resolves domain names?  ",
            "options": [
                {"option_text": "  DNS  ", "is_correct": True},
                {"option_text": "SSH", "is_correct": False},
            ],
        }
    ],
}

FULL_QUIZ = {
    "id": QUIZ_ID,
    "course_id": COURSE_ID,
    "title": "Networking basics",
    "created_by": "lecturer-1",
    "created_at": "2026-12-29T10:00:00+00:00",
    "questions": [
        {
            "id": "question-1",
            "quiz_id": QUIZ_ID,
            "question_text": "Which protocol resolves domain names?",
            "position": 0,
            "created_at": "2026-12-29T10:00:00+00:00",
            "options": [
                {
                    "id": "option-1",
                    "question_id": "question-1",
                    "option_text": "DNS",
                    "is_correct": True,
                    "position": 0,
                    "created_at": "2026-12-29T10:00:00+00:00",
                },
                {
                    "id": "option-2",
                    "question_id": "question-1",
                    "option_text": "SSH",
                    "is_correct": False,
                    "position": 1,
                    "created_at": "2026-12-29T10:00:00+00:00",
                },
            ],
        }
    ],
}


@pytest.fixture
def authorized_client(monkeypatch):
    app.dependency_overrides.clear()
    lecturer = authorization_service.LecturerPrincipal("lecturer-1", TOKEN)
    app.dependency_overrides[get_current_lecturer] = lambda: lecturer
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_create_quiz_returns_full_detail_and_saves_with_callers_token(
    authorized_client, monkeypatch
):
    calls = []

    def create_quiz(course_id, title, questions, access_token):
        calls.append((course_id, title, questions, access_token))
        return FULL_QUIZ

    monkeypatch.setattr(supabase_client, "create_quiz", create_quiz)

    response = authorized_client.post(BASE, json=CREATE_REQUEST)

    assert response.status_code == 201
    result = response.json()
    assert result["id"] == QUIZ_ID
    assert result["course_id"] == COURSE_ID
    assert result["created_by"] == "lecturer-1"
    assert result["questions"][0]["options"][0]["is_correct"] is True
    assert result["questions"][0]["options"][1]["is_correct"] is False
    assert calls == [
        (
            COURSE_ID,
            "Networking basics",
            [{
                "question_text": "Which protocol resolves domain names?",
                "options": [
                    {"option_text": "DNS", "is_correct": True},
                    {"option_text": "SSH", "is_correct": False},
                ],
            }],
            TOKEN,
        )
    ]


def test_list_quizzes_returns_metadata_only(authorized_client, monkeypatch):
    rows = [{
        "id": QUIZ_ID,
        "course_id": COURSE_ID,
        "title": "Networking basics",
        "created_by": "lecturer-1",
        "created_at": "2026-12-29T10:00:00+00:00",
    }]
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "list_quizzes",
        lambda course_id, token: calls.append((course_id, token)) or rows,
    )

    response = authorized_client.get(BASE)

    assert response.status_code == 200
    assert response.json()[0]["title"] == "Networking basics"
    assert "questions" not in response.json()[0]
    assert calls == [(COURSE_ID, TOKEN)]


def test_get_quiz_returns_full_detail_for_reopening(authorized_client, monkeypatch):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "get_quiz",
        lambda quiz_id, course_id, token: calls.append((quiz_id, course_id, token)) or FULL_QUIZ,
    )

    response = authorized_client.get(f"{BASE}/{QUIZ_ID}")

    assert response.status_code == 200
    assert response.json()["questions"][0]["options"][0]["is_correct"] is True
    assert calls == [(QUIZ_ID, COURSE_ID, TOKEN)]


@pytest.mark.parametrize(
    "payload",
    [
        {**CREATE_REQUEST, "title": "   "},
        {**CREATE_REQUEST, "questions": []},
        {
            **CREATE_REQUEST,
            "questions": [{**CREATE_REQUEST["questions"][0], "question_text": "  "}],
        },
        {
            **CREATE_REQUEST,
            "questions": [{
                **CREATE_REQUEST["questions"][0],
                "options": [{"option_text": "Only one", "is_correct": True}],
            }],
        },
        {
            **CREATE_REQUEST,
            "questions": [{
                **CREATE_REQUEST["questions"][0],
                "options": [
                    {"option_text": " ", "is_correct": True},
                    {"option_text": "Other", "is_correct": False},
                ],
            }],
        },
        {
            **CREATE_REQUEST,
            "questions": [{
                **CREATE_REQUEST["questions"][0],
                "options": [
                    {"option_text": "A", "is_correct": False},
                    {"option_text": "B", "is_correct": False},
                ],
            }],
        },
        {
            **CREATE_REQUEST,
            "questions": [{
                **CREATE_REQUEST["questions"][0],
                "options": [
                    {"option_text": "A", "is_correct": True},
                    {"option_text": "B", "is_correct": True},
                ],
            }],
        },
        {
            **CREATE_REQUEST,
            "questions": [{
                **CREATE_REQUEST["questions"][0],
                "options": [
                    {"option_text": "A", "is_correct": "true"},
                    {"option_text": "B", "is_correct": False},
                ],
            }],
        },
    ],
)
def test_invalid_quiz_payload_returns_422_without_writing(
    authorized_client, monkeypatch, payload
):
    monkeypatch.setattr(
        supabase_client,
        "create_quiz",
        lambda *_: pytest.fail("invalid quiz payload reached persistence"),
    )

    response = authorized_client.post(BASE, json=payload)

    assert response.status_code == 422
    assert response.json()["detail"]


def test_blank_course_id_returns_400(authorized_client):
    response = authorized_client.post(
        "/api/courses/%20%20/quizzes",
        json=CREATE_REQUEST,
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/courses/%20%20/quizzes"),
        ("get", f"{BASE}/%20%20"),
        ("get", "/api/courses/%20%20/quizzes/quiz-1"),
    ],
)
def test_read_endpoints_reject_blank_path_ids(authorized_client, method, path):
    response = getattr(authorized_client, method)(path)

    assert response.status_code == 400


@pytest.mark.parametrize("authorization", [None, "Basic invalid", "Bearer invalid"])
def test_missing_or_invalid_lecturer_authentication_returns_401(
    monkeypatch, authorization
):
    app.dependency_overrides.clear()
    monkeypatch.setattr(
        authorization_service,
        "authenticate_lecturer",
        lambda *_: (_ for _ in ()).throw(
            authorization_service.LecturerAuthenticationRequired()
        ),
    )
    headers = {} if authorization is None else {"Authorization": authorization}

    response = TestClient(app).post(BASE, json=CREATE_REQUEST, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_disallowed_role_returns_403_without_database_access(monkeypatch):
    app.dependency_overrides.clear()
    monkeypatch.setattr(
        authorization_service,
        "authenticate_lecturer",
        lambda *_: (_ for _ in ()).throw(authorization_service.LecturerNotAuthorized()),
    )
    monkeypatch.setattr(
        supabase_client,
        "create_quiz",
        lambda *_: pytest.fail("disallowed role reached quiz persistence"),
    )

    response = TestClient(app).post(BASE, json=CREATE_REQUEST, headers=AUTH)

    assert response.status_code == 403


def test_nonmember_lecturer_returns_403_without_database_access(
    authorized_client, monkeypatch
):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        supabase_client,
        "create_quiz",
        lambda *_: pytest.fail("nonmember reached quiz persistence"),
    )

    response = authorized_client.post(BASE, json=CREATE_REQUEST)

    assert response.status_code == 403


def test_service_validation_error_returns_422(authorized_client, monkeypatch):
    monkeypatch.setattr(
        courses_service,
        "create_quiz",
        lambda *_: (_ for _ in ()).throw(courses_service.InvalidQuiz("bad quiz")),
    )

    response = authorized_client.post(BASE, json=CREATE_REQUEST)

    assert response.status_code == 422
    assert response.json()["detail"] == "bad quiz"


@pytest.mark.parametrize("failure_point", ["authentication", "membership"])
def test_unavailable_authorization_provider_returns_503(
    monkeypatch, authorized_client, failure_point
):
    if failure_point == "authentication":
        app.dependency_overrides.clear()
        monkeypatch.setattr(
            authorization_service,
            "authenticate_lecturer",
            lambda *_: (_ for _ in ()).throw(
                authorization_service.AuthenticationProviderUnavailable()
            ),
        )
        response = TestClient(app).post(BASE, json=CREATE_REQUEST, headers=AUTH)
    else:
        monkeypatch.setattr(
            authorization_service,
            "verify_lecturer_course_access",
            lambda *_: (_ for _ in ()).throw(
                authorization_service.EnrollmentAuthorizationUnavailable()
            ),
        )
        response = authorized_client.post(BASE, json=CREATE_REQUEST)

    assert response.status_code == 503


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (supabase_client.SupabaseNotConfigured(), 503),
        (supabase_client.SupabaseResponseError(), 502),
        (httpx.ConnectError("down"), 502),
    ],
)
def test_create_quiz_maps_supabase_errors(
    authorized_client, monkeypatch, error, expected_status
):
    monkeypatch.setattr(
        supabase_client,
        "create_quiz",
        lambda *_: (_ for _ in ()).throw(error),
    )

    response = authorized_client.post(BASE, json=CREATE_REQUEST)

    assert response.status_code == expected_status


def test_missing_or_cross_course_quiz_returns_404(authorized_client, monkeypatch):
    calls = []
    monkeypatch.setattr(
        supabase_client,
        "get_quiz",
        lambda quiz_id, course_id, token: calls.append((quiz_id, course_id, token)) or None,
    )

    response = authorized_client.get(f"{BASE}/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "Quiz not found"
    assert calls == [("missing", COURSE_ID, TOKEN)]


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (authorization_service.LecturerNotAuthorized(), 403),
        (authorization_service.EnrollmentAuthorizationUnavailable(), 503),
        (courses_service.QuizNotFound(), 404),
        (courses_service.InvalidQuiz("bad quiz"), 422),
        (supabase_client.SupabaseNotConfigured(), 503),
        (supabase_client.SupabaseResponseError(), 502),
        (httpx.ConnectError("down"), 502),
    ],
)
def test_read_quiz_maps_service_and_supabase_errors(
    authorized_client, monkeypatch, error, expected_status
):
    monkeypatch.setattr(
        courses_service,
        "list_quizzes",
        lambda *_: (_ for _ in ()).throw(error),
    )

    response = authorized_client.get(BASE)

    assert response.status_code == expected_status


@pytest.mark.parametrize(
    ("quiz", "message"),
    [
        ({"title": " ", "questions": [{"question_text": "Q", "options": []}]}, "title"),
        ({"title": "Quiz", "questions": []}, "at least one question"),
        ({"title": "Quiz", "questions": ["bad"]}, "must be an object"),
        (
            {"title": "Quiz", "questions": [{"question_text": " ", "options": []}]},
            "question_text",
        ),
        (
            {"title": "Quiz", "questions": [{"question_text": "Q", "options": [{"option_text": "A"}]}]},
            "at least two options",
        ),
        (
            {"title": "Quiz", "questions": [{
                "question_text": "Q",
                "options": [{"option_text": "A"}, "bad"],
            }]},
            "must be an object",
        ),
        (
            {"title": "Quiz", "questions": [{
                "question_text": "Q",
                "options": [{"option_text": " "}, {"option_text": "B", "is_correct": True}],
            }]},
            "option_text",
        ),
        (
            {"title": "Quiz", "questions": [{
                "question_text": "Q",
                "options": [
                    {"option_text": "A", "is_correct": True},
                    {"option_text": "B", "is_correct": "yes"},
                ],
            }]},
            "is_correct",
        ),
    ],
)
def test_service_revalidates_nested_quiz_content(monkeypatch, quiz, message):
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: True)
    monkeypatch.setattr(
        supabase_client,
        "create_quiz",
        lambda *_: pytest.fail("invalid service payload reached persistence"),
    )

    with pytest.raises(courses_service.InvalidQuiz, match=message):
        courses_service.create_quiz(
            COURSE_ID,
            quiz,
            authorization_service.LecturerPrincipal("lecturer-1", TOKEN),
        )


def test_service_checks_access_before_validation_and_persistence(monkeypatch):
    checks = []
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, token: checks.append((lecturer_id, course_id, token)) or True,
    )
    monkeypatch.setattr(
        supabase_client,
        "create_quiz",
        lambda *_: pytest.fail("invalid service payload reached persistence"),
    )

    with pytest.raises(courses_service.InvalidQuiz, match="exactly one correct option"):
        courses_service.create_quiz(
            COURSE_ID,
            {
                "title": "Quiz",
                "questions": [{
                    "question_text": "Question",
                    "options": [
                        {"option_text": "A", "is_correct": False},
                        {"option_text": "B", "is_correct": False},
                    ],
                }],
            },
            authorization_service.LecturerPrincipal("lecturer-1", TOKEN),
        )

    assert checks == [("lecturer-1", COURSE_ID, TOKEN)]


@pytest.mark.parametrize(
    ("action", "args"),
    [
        (courses_service.create_quiz, (" ", {"title": "Quiz", "questions": []})),
        (courses_service.list_quizzes, (" ",)),
        (courses_service.get_quiz, (" ", QUIZ_ID)),
        (courses_service.get_quiz, (COURSE_ID, " ")),
    ],
)
def test_service_rejects_blank_quiz_identifiers(action, args):
    with pytest.raises(courses_service.InvalidQuiz):
        action(
            *args,
            authorization_service.LecturerPrincipal("lecturer-1", TOKEN),
        )


def test_detail_adapter_filters_by_both_ids_and_uses_caller_token(monkeypatch):
    captured = {}

    def select_as_user(table, token, params):
        captured.update(table=table, token=token, params=params)
        return []

    monkeypatch.setattr(supabase_client, "select_as_user", select_as_user)

    assert supabase_client.get_quiz(QUIZ_ID, COURSE_ID, TOKEN) is None
    assert captured["table"] == "quizzes"
    assert captured["token"] == TOKEN
    assert captured["params"]["id"] == f"eq.{QUIZ_ID}"
    assert captured["params"]["course_id"] == f"eq.{COURSE_ID}"
    assert "is_correct" in captured["params"]["select"]
    # Supabase answers with the table names unless the query renames them (AB#268).
    assert "questions:quiz_questions(" in captured["params"]["select"]
    assert "options:quiz_options(" in captured["params"]["select"]
    assert captured["params"]["questions.order"] == "position.asc"
    assert captured["params"]["questions.options.order"] == "position.asc"


def test_quiz_list_adapter_asks_for_the_newest_first(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        supabase_client, "select_as_user", lambda table, token, params: captured.update(params) or []
    )

    assert supabase_client.list_quizzes(COURSE_ID, TOKEN) == []
    assert captured["order"].startswith("created_at.desc")


def test_detail_adapter_returns_and_validates_nested_quiz(monkeypatch):
    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: [FULL_QUIZ])

    assert supabase_client.get_quiz(QUIZ_ID, COURSE_ID, TOKEN) == FULL_QUIZ


def test_detail_adapter_rejects_response_for_other_course(monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda *_: [{**FULL_QUIZ, "course_id": "course-2"}],
    )

    with pytest.raises(supabase_client.SupabaseResponseError, match="outside the requested course"):
        supabase_client.get_quiz(QUIZ_ID, COURSE_ID, TOKEN)


def test_detail_adapter_wraps_invalid_supabase_data(monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda *_: (_ for _ in ()).throw(ValueError("bad json")),
    )

    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.get_quiz(QUIZ_ID, COURSE_ID, TOKEN)


def test_quiz_list_adapter_returns_valid_rows(monkeypatch):
    rows = [{
        "id": QUIZ_ID,
        "course_id": COURSE_ID,
        "title": "Networking basics",
        "created_by": "lecturer-1",
        "created_at": "2026-12-29T10:00:00Z",
    }]
    monkeypatch.setattr(supabase_client, "select_as_user", lambda *_: rows)

    assert supabase_client.list_quizzes(COURSE_ID, TOKEN) == rows


def test_quiz_list_adapter_rejects_rows_from_wrong_course(monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "select_as_user",
        lambda *_: [{
            "id": QUIZ_ID,
            "course_id": "course-2",
            "title": "Other course",
            "created_by": "lecturer-1",
            "created_at": "2026-12-29T10:00:00Z",
        }],
    )

    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.list_quizzes(COURSE_ID, TOKEN)


def test_create_quiz_adapter_sends_one_atomic_rpc_with_user_token(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        supabase_client,
        "_config",
        lambda: ("https://supabase.example", "anon-key"),
    )

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return FULL_QUIZ

    def post(url, json, headers, timeout):
        captured.update(url=url, json=json, headers=headers, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr(supabase_client.httpx, "post", post)

    result = supabase_client.create_quiz(
        COURSE_ID,
        "Networking basics",
        CREATE_REQUEST["questions"],
        TOKEN,
    )

    assert result == FULL_QUIZ
    assert captured["url"].endswith("/rpc/create_course_quiz")
    assert captured["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert captured["json"]["p_course_id"] == COURSE_ID
    assert captured["json"]["p_title"] == "Networking basics"


def test_create_quiz_adapter_wraps_invalid_json(monkeypatch):
    monkeypatch.setattr(
        supabase_client,
        "_config",
        lambda: ("https://supabase.example", "anon-key"),
    )

    class InvalidJsonResponse:
        def raise_for_status(self):
            return None

        def json(self):
            raise ValueError("invalid json")

    monkeypatch.setattr(
        supabase_client.httpx,
        "post",
        lambda *args, **kwargs: InvalidJsonResponse(),
    )

    with pytest.raises(supabase_client.SupabaseResponseError):
        supabase_client.create_quiz(COURSE_ID, "Quiz", [], TOKEN)


def test_quiz_data_adapter_rejects_malformed_nested_detail():
    malformed_quizzes = [
        {"id": QUIZ_ID},
        {**FULL_QUIZ, "questions": "invalid"},
        {**FULL_QUIZ, "questions": [{}]},
        {
            **FULL_QUIZ,
            "questions": [{**FULL_QUIZ["questions"][0], "options": "invalid"}],
        },
        {
            **FULL_QUIZ,
            "questions": [{
                **FULL_QUIZ["questions"][0],
                "options": [{}],
            }],
        },
        {
            **FULL_QUIZ,
            "questions": [{
                **FULL_QUIZ["questions"][0],
                "options": [{
                    **FULL_QUIZ["questions"][0]["options"][0],
                    "is_correct": "true",
                }],
            }],
        },
    ]
    for quiz in malformed_quizzes:
        with pytest.raises(supabase_client.SupabaseResponseError):
            supabase_client._validate_quiz_response(quiz)

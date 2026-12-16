"""AB#197: explanations are added by the real submit endpoint. Supabase and Gemini are mocked."""
import asyncio
import copy
import json
from uuid import uuid4

import httpx
import pytest

from app.data import practice_repository, supabase_client
from app.main import app
from app.services import ai_service, explanation_service, practice_service

STUDENT = uuid4()
ATTEMPT = uuid4()
PATH = f"/api/ai/practice/attempts/{ATTEMPT}/submit"

STORED = {
    "correct": 3,
    "total": 5,
    "percentage": 60,
    "wrongAnswers": [
        {"questionId": 0, "questionText": "2+2?", "studentAnswer": "5",
         "correctAnswer": "4", "explanation": None},
        {"questionId": 3, "questionText": "Capital of France?", "studentAnswer": "",
         "correctAnswer": "Paris", "explanation": "Already explained"},
    ],
}


@pytest.fixture
def env(monkeypatch):
    class Env:
        result = copy.deepcopy(STORED)
        submit_error = None
        ai_error = None
        ai_delay = 0
        reply = json.dumps({"explanations": [{"id": 0, "explanation": "Two and two make four."}]})
        calls = []

    env = Env()
    env.calls = []

    async def authenticate(token):
        return STUDENT if token == "student" else None

    async def submit(attempt_id, owner, answers):
        if env.submit_error:
            raise env.submit_error
        return env.result

    async def generate(instruction, *, json_schema, source):
        env.calls.append(source)
        await asyncio.sleep(env.ai_delay)
        if env.ai_error:
            raise env.ai_error
        return env.reply

    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_repository, "submit_attempt", submit)
    monkeypatch.setattr(ai_service, "generate_text", generate)
    monkeypatch.setattr(explanation_service, "rate_limiter", practice_service.PracticeRateLimiter())
    return env


def submit(token="student"):
    async def call():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local") as client:
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            return await client.post(PATH, json={"answers": [1] * 5}, headers=headers)

    return asyncio.run(call())


def test_missing_explanation_is_filled_and_existing_one_is_kept(env):
    response = submit()
    assert response.status_code == 200
    wrong = response.json()["wrongAnswers"]
    assert [item["explanation"] for item in wrong] == ["Two and two make four.", "Already explained"]
    assert response.json()["percentage"] == 60
    assert response.headers["Cache-Control"] == "private, no-store"


def test_only_question_and_answers_of_missing_items_are_sent_to_the_ai(env):
    submit()
    assert [json.loads(source) for source in env.calls] == [[
        {"id": 0, "question": "2+2?", "student_answer": "5", "correct_answer": "4"},
    ]]


@pytest.mark.parametrize("wrong", [[], [STORED["wrongAnswers"][1]]])
def test_no_ai_call_when_nothing_is_missing(env, wrong):
    env.result["wrongAnswers"] = wrong
    assert submit().status_code == 200
    assert env.calls == []


@pytest.mark.parametrize("token", [None, "not-a-session"])
def test_nothing_is_revealed_without_a_valid_login(env, token):
    response = submit(token)
    assert response.status_code == 401
    assert "correctAnswer" not in response.text
    assert env.calls == []


@pytest.mark.parametrize(("error", "status"), [
    (practice_repository.PracticeNotFound(), 404),  # someone else's, expired or no course access
    (practice_repository.InvalidAnswers(), 422),
    (practice_repository.PracticeStorageUnavailable(), 503),
])
def test_nothing_is_revealed_when_the_submission_is_refused(env, error, status):
    env.submit_error = error
    response = submit()
    assert response.status_code == status
    assert "correctAnswer" not in response.text
    assert env.calls == []


@pytest.mark.parametrize("error", [RuntimeError("no key"), httpx.ConnectError("down")])
def test_ai_failure_still_returns_the_result(env, error):
    env.ai_error = error
    response = submit()
    assert response.status_code == 200
    assert response.json() == STORED


def test_slow_ai_still_returns_the_result(env, monkeypatch):
    monkeypatch.setattr(explanation_service, "TIMEOUT_SECONDS", 0.01)
    env.ai_delay = 1
    assert submit().json() == STORED


@pytest.mark.parametrize("reply", [
    "not json", "[]", json.dumps({"explanations": [{"id": 99, "explanation": "wrong id"}]}),
    json.dumps({"explanations": [{"id": 0, "explanation": "   "}]}),
])
def test_invalid_ai_answer_is_ignored(env, reply):
    env.reply = reply
    assert submit().json() == STORED


def test_repeated_submissions_are_rate_limited_before_calling_the_ai(env):
    for _ in range(12):
        assert submit().status_code == 200
    assert len(env.calls) == 10

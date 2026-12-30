import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.api import practice_routes
from app.data import practice_repository, supabase_client
from app.main import app
from app.services import explanation_service, practice_service

STUDENT = uuid4()
AUTH = {"Authorization": "Bearer student"}
PATH = "/api/ai/practice"


def http_client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local")


@pytest.fixture
def authenticated(monkeypatch):
    async def authenticate(token):
        return STUDENT if token == "student" else None

    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(explanation_service, "rate_limiter", practice_service.PracticeRateLimiter())


def test_submit_evaluates_all_correct_answers_without_calling_ai(authenticated, monkeypatch):
    attempt_id = uuid4()
    ai_calls = []

    async def submit(received_attempt_id, owner, answers):
        assert received_attempt_id == attempt_id
        assert owner == STUDENT
        assert answers == [0, 1, 2, 3, 1]
        return {"correct": 5, "total": 5, "percentage": 100, "wrongAnswers": []}

    async def generate(*args, **kwargs):
        ai_calls.append((args, kwargs))
        return "{}"

    monkeypatch.setattr(practice_repository, "submit_attempt", submit)
    monkeypatch.setattr(explanation_service.ai_service, "generate_text", generate)

    async def scenario():
        async with http_client() as client:
            response = await client.post(
                f"{PATH}/attempts/{attempt_id}/submit",
                headers=AUTH,
                json={"answers": [0, 1, 2, 3, 1]},
            )
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "private, no-store"
            assert response.json() == {"correct": 5, "total": 5, "percentage": 100, "wrongAnswers": []}
            assert ai_calls == []

    asyncio.run(scenario())


def test_submit_enriches_missing_explanations_and_preserves_existing_feedback(authenticated, monkeypatch):
    attempt_id = uuid4()

    async def submit(received_attempt_id, owner, answers):
        assert received_attempt_id == attempt_id
        assert answers == [0, None, 1, 2, 3]
        return {
            "correct": 3,
            "total": 5,
            "percentage": 60,
            "wrongAnswers": [
                {
                    "questionId": 0,
                    "questionText": "שאלה 1",
                    "studentAnswer": "אפשרות א",
                    "correctAnswer": "אפשרות ב",
                    "explanation": "הסבר קיים מהחומר",
                },
                {
                    "questionId": 1,
                    "questionText": "שאלה 2",
                    "studentAnswer": "",
                    "correctAnswer": "אפשרות ג",
                    "explanation": None,
                },
            ],
        }

    async def generate(instruction, *, source, json_schema):
        items = json.loads(source)
        assert len(items) == 1
        assert items[0]["id"] == 1
        assert items[0]["question"] == "שאלה 2"
        return json.dumps(
            {"explanations": [{"id": 1, "explanation": "הסבר חינוכי חדש מה-AI"}]},
            ensure_ascii=False,
        )

    monkeypatch.setattr(practice_repository, "submit_attempt", submit)
    monkeypatch.setattr(explanation_service.ai_service, "generate_text", generate)

    async def scenario():
        async with http_client() as client:
            response = await client.post(
                f"{PATH}/attempts/{attempt_id}/submit",
                headers=AUTH,
                json={"answers": [0, None, 1, 2, 3]},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["correct"] == 3
            assert data["percentage"] == 60
            assert data["wrongAnswers"][0]["explanation"] == "הסבר קיים מהחומר"
            assert data["wrongAnswers"][1]["explanation"] == "הסבר חינוכי חדש מה-AI"

    asyncio.run(scenario())


def test_submit_returns_evaluation_even_if_ai_explanation_fails(authenticated, monkeypatch):
    attempt_id = uuid4()

    async def submit(received_attempt_id, owner, answers):
        return {
            "correct": 4,
            "total": 5,
            "percentage": 80,
            "wrongAnswers": [
                {
                    "questionId": 0,
                    "questionText": "שאלה 1",
                    "studentAnswer": "אפשרות א",
                    "correctAnswer": "אפשרות ב",
                    "explanation": None,
                },
            ],
        }

    async def failing_generate(*args, **kwargs):
        raise RuntimeError("AI unavailable")

    monkeypatch.setattr(practice_repository, "submit_attempt", submit)
    monkeypatch.setattr(explanation_service.ai_service, "generate_text", failing_generate)

    async def scenario():
        async with http_client() as client:
            response = await client.post(
                f"{PATH}/attempts/{attempt_id}/submit",
                headers=AUTH,
                json={"answers": [0, 1, 1, 1, 1]},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["correct"] == 4
            assert data["percentage"] == 80
            assert data["wrongAnswers"][0]["explanation"] is None

    asyncio.run(scenario())


@pytest.mark.parametrize("payload", [
    {"answers": [0, 1, 2, 3]},
    {"answers": [0] * 11},
    {"answers": [0, 1, 2, 4, 0]},
    {"answers": [0, -1, 2, 3, 0]},
    {"answers": ["0", 1, 2, 3, 0]},
    {"answers": [True, 1, 2, 3, 0]},
    {"answers": [0, 1, 2, 3, 0], "unexpected": True},
])
def test_submit_rejects_invalid_answer_payloads(authenticated, monkeypatch, payload):
    called = []

    async def submit(*args):
        called.append(args)
        return {}

    monkeypatch.setattr(practice_repository, "submit_attempt", submit)

    async def scenario():
        async with http_client() as client:
            response = await client.post(
                f"{PATH}/attempts/{uuid4()}/submit",
                headers=AUTH,
                json=payload,
            )
            assert response.status_code == 422
            assert called == []

    asyncio.run(scenario())


@pytest.mark.parametrize(("error", "expected_status"), [
    (practice_repository.PracticeNotFound, 404),
    (practice_repository.InvalidAnswers, 422),
    (practice_repository.PracticeStorageUnavailable, 503),
])
def test_submit_maps_repository_errors_to_http_statuses(authenticated, monkeypatch, error, expected_status):
    async def submit(*args):
        raise error

    monkeypatch.setattr(practice_repository, "submit_attempt", submit)

    async def scenario():
        async with http_client() as client:
            response = await client.post(
                f"{PATH}/attempts/{uuid4()}/submit",
                headers=AUTH,
                json={"answers": [0, 1, 2, 3, 0]},
            )
            assert response.status_code == expected_status

    asyncio.run(scenario())


def test_submit_requires_authentication(authenticated):
    async def scenario():
        async with http_client() as client:
            no_header = await client.post(
                f"{PATH}/attempts/{uuid4()}/submit",
                json={"answers": [0, 1, 2, 3, 0]},
            )
            invalid_token = await client.post(
                f"{PATH}/attempts/{uuid4()}/submit",
                headers={"Authorization": "Bearer invalid"},
                json={"answers": [0, 1, 2, 3, 0]},
            )
            assert no_header.status_code == 401
            assert invalid_token.status_code == 401

    asyncio.run(scenario())
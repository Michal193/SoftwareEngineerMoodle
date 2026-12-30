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
EXAM = {"course_id": "software", "mode": "exam"}
PATH = "/api/ai/practice"


def exam_questions():
    return [
        {
            "question": f"שאלת סימולציה {i + 1}",
            "options": ["אפשרות א", "אפשרות ב", "אפשרות ג", "אפשרות ד"],
            "correct_option": 2,
            "explanation": f"הסבר לשאלה {i + 1}",
        }
        for i in range(10)
    ]


def http_client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local")


@pytest.mark.parametrize(("submitted_answers", "expected_correct", "expected_percentage"), [
    ([2] * 10, 10, 100),
    ([2] * 7 + [0, 1, None], 7, 70),
    ([0] * 9 + [None], 0, 0),
])
def test_exam_simulation_hides_answer_key_and_calculates_score_on_server(
    monkeypatch, submitted_answers, expected_correct, expected_percentage,
):
    stored_attempts = {}

    async def authenticate(token):
        return STUDENT if token == "student" else None

    async def generate(prompt, *, json_schema, source):
        assert "exactly 10 " in prompt
        return json.dumps({"questions": exam_questions()}, ensure_ascii=False)

    async def create(owner, course_id, topic_id, mode, source, items):
        assert owner == STUDENT
        assert mode == "exam"
        assert topic_id is None
        assert len(items) == 10
        attempt_id = uuid4()
        stored_attempts[attempt_id] = items
        return attempt_id

    async def submit(attempt_id, owner, answers):
        items = stored_attempts[attempt_id]
        if len(answers) != len(items):
            raise practice_repository.InvalidAnswers
        correct_count = 0
        wrong_answers = []
        for index, (item, answer) in enumerate(zip(items, answers)):
            if answer == item["correct_option"]:
                correct_count += 1
            else:
                wrong_answers.append({
                    "questionId": index,
                    "questionText": item["question"],
                    "studentAnswer": "" if answer is None else item["options"][answer],
                    "correctAnswer": item["options"][item["correct_option"]],
                    "explanation": item["explanation"],
                })
        total = len(items)
        return {
            "correct": correct_count,
            "total": total,
            "percentage": round(correct_count * 100 / total),
            "wrongAnswers": wrong_answers,
        }

    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_service.ai_service, "generate_text", generate)
    monkeypatch.setattr(practice_repository, "create_attempt", create)
    monkeypatch.setattr(practice_repository, "submit_attempt", submit)

    async def scenario():
        async with http_client() as client:
            start_response = await client.post(f"{PATH}/attempts", headers=AUTH, json=EXAM)
            assert start_response.status_code == 201, start_response.text
            assert start_response.headers["Cache-Control"] == "private, no-store"
            start_data = start_response.json()
            assert len(start_data["questions"]) == 10
            for question in start_data["questions"]:
                assert set(question) == {"id", "question", "options"}
                assert "correct_option" not in question
                assert "explanation" not in question

            submit_response = await client.post(
                f"{PATH}/attempts/{start_data['id']}/submit",
                headers=AUTH,
                json={"answers": submitted_answers},
            )
            assert submit_response.status_code == 200, submit_response.text
            assert submit_response.headers["Cache-Control"] == "private, no-store"
            result = submit_response.json()
            assert result["correct"] == expected_correct
            assert result["total"] == 10
            assert result["percentage"] == expected_percentage
            assert len(result["wrongAnswers"]) == 10 - expected_correct

    asyncio.run(scenario())


def test_exam_submission_uses_only_private_practice_rpc_and_never_writes_official_grades(monkeypatch):
    attempt_id = uuid4()
    requested_paths = []

    def handle_supabase(request):
        requested_paths.append(request.url.path)
        assert request.url.path.endswith("/rpc/submit_practice_attempt")
        assert "grades" not in str(request.url).lower()
        assert json.loads(request.content) == {
            "p_attempt_id": str(attempt_id),
            "p_user_id": str(STUDENT),
            "p_answers": [2] * 7 + [0, 1, None],
        }
        return httpx.Response(200, json={
            "correct": 7,
            "total": 10,
            "percentage": 70,
            "wrongAnswers": [],
        })

    client_class = httpx.AsyncClient
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_AI_SERVICE_ROLE_KEY", "private-practice-key")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_class(
        transport=httpx.MockTransport(handle_supabase), **kw,
    ))

    result = asyncio.run(
        practice_repository.submit_attempt(attempt_id, STUDENT, [2] * 7 + [0, 1, None])
    )
    assert result == {"correct": 7, "total": 10, "percentage": 70, "wrongAnswers": []}
    assert requested_paths == ["/rest/v1/rpc/submit_practice_attempt"]


def test_exam_mode_rejects_topic_and_mismatched_answer_count(monkeypatch):
    async def authenticate(token):
        return STUDENT if token == "student" else None

    async def submit(attempt_id, owner, answers):
        if len(answers) != 10:
            raise practice_repository.InvalidAnswers
        return {"correct": 0, "total": 10, "percentage": 0, "wrongAnswers": []}

    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(explanation_service, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_repository, "submit_attempt", submit)

    async def scenario():
        async with http_client() as client:
            with_topic = await client.post(
                f"{PATH}/attempts",
                headers=AUTH,
                json={"course_id": "software", "topic_id": "requirements", "mode": "exam"},
            )
            assert with_topic.status_code == 422

            too_few_answers = await client.post(
                f"{PATH}/attempts/{uuid4()}/submit",
                headers=AUTH,
                json={"answers": [0, 1, 2, 3, 0]},
            )
            assert too_few_answers.status_code == 422

    asyncio.run(scenario())
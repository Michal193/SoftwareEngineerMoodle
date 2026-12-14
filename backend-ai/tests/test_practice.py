import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.api import practice_routes
from app.data import courses_client, supabase_client
from app.main import app
from app.services import practice_service

STUDENT = uuid4()
OTHER_STUDENT = uuid4()
AUTH = {"Authorization": "Bearer student"}
PRACTICE = {"course_id": "software", "topic_id": "requirements", "mode": "practice"}
EXAM = {"course_id": "software", "mode": "exam"}
PATH = "/api/ai/practice"


def questions(count):
    return [
        {
            "question": f"שאלה {i}",
            "options": ["אחת", "שתיים", "שלוש", "ארבע"],
            "correct_option": 1,
            "explanation": None if i == 0 else f"הסבר {i}",
        }
        for i in range(count)
    ]


@pytest.fixture
def provider(monkeypatch):
    outbound = []

    async def authenticate(token):
        return {"student": STUDENT, "different-student": OTHER_STUDENT}.get(token)

    async def generate(prompt, *, json_schema, source):
        outbound.append((prompt, source))
        count = 10 if "exactly 10 " in prompt else 5
        return json.dumps({"questions": questions(count)}, ensure_ascii=False)

    monkeypatch.setattr(practice_routes, "sessions", practice_service.PracticeSessions())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_service.ai_service, "generate_text", generate)
    return outbound


def http_client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local")


@pytest.mark.parametrize(("body", "count"), [(PRACTICE, 5), (EXAM, 10)])
def test_practice_workflow_scores_and_keeps_answers_private(provider, body, count):
    async def scenario():
        async with http_client() as client:
            assert (await client.get(f"{PATH}/catalog")).status_code == 401
            catalog = await client.get(f"{PATH}/catalog", headers=AUTH)
            assert catalog.status_code == 200
            assert "text" not in catalog.json()[0]["topics"][0]
            attempt = await client.post(f"{PATH}/attempts", json=body, headers=AUTH)
            assert attempt.status_code == 201, attempt.text
            assert attempt.headers["Cache-Control"] == "private, no-store"
            data = attempt.json()
            assert len(data["questions"]) == count
            assert set(data["questions"][0]) == {"id", "question", "options"}
            assert len(provider) == 1
            assert "בדיקת יחידה" in provider[0][1]
            assert ("ספרינט" in provider[0][1]) == (count == 10)

            endpoint = f"{PATH}/attempts/{data['id']}/submit"
            answers = {"answers": [None, 0] + [1] * (count - 2)}
            denied = await client.post(endpoint, json=answers, headers={
                "Authorization": "Bearer different-student",
            })
            assert denied.status_code == 404
            invalid = await client.post(endpoint, json={"answers": [4] * count}, headers=AUTH)
            assert invalid.status_code == 422
            result = await client.post(endpoint, json=answers, headers=AUTH)
            assert result.status_code == 200
            assert result.json()["correct"] == count - 2
            assert result.json()["percentage"] == round((count - 2) * 100 / count)
            wrong = result.json()["wrongAnswers"]
            assert wrong[0]["studentAnswer"] == "" and wrong[0]["explanation"] is None
            assert wrong[1]["correctAnswer"] == "שתיים" and wrong[1]["explanation"] == "הסבר 1"
            retry = await client.post(endpoint, json={"answers": [1] * count}, headers=AUTH)
            assert retry.json() == result.json()
            assert len(provider) == 1

    asyncio.run(scenario())


def test_concurrent_requests_are_limited_before_contacting_gemini(provider):
    async def scenario():
        async with http_client() as client:
            responses = await asyncio.gather(*[
                client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE) for _ in range(11)
            ])
            assert sorted(response.status_code for response in responses) == [201] * 10 + [429]
            limited = next(response for response in responses if response.status_code == 429)
            assert 1 <= int(limited.headers["Retry-After"]) <= 60
            assert len(provider) == 10
            other = await client.post(f"{PATH}/attempts", headers={
                "Authorization": "Bearer different-student",
            }, json=PRACTICE)
            assert other.status_code == 201

    asyncio.run(scenario())


def test_100_different_students_can_request_practice_in_parallel(provider, monkeypatch):
    async def authenticate(token):
        return uuid4()

    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)

    async def scenario():
        async with http_client() as client:
            responses = await asyncio.gather(*[
                client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE) for _ in range(100)
            ])
            assert all(response.status_code == 201 for response in responses)
            assert len(provider) == 100

    asyncio.run(scenario())


def test_invalid_provider_result_can_be_retried(provider, monkeypatch):
    async def bad_generation(*args, **kwargs):
        invalid = questions(5)
        invalid[0]["options"] = ["אחת", "אחת", "שלוש", "ארבע"]
        return json.dumps({"questions": invalid})

    async def scenario():
        async with http_client() as client:
            with monkeypatch.context() as patch:
                patch.setattr(practice_service.ai_service, "generate_text", bad_generation)
                response = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
                assert response.status_code == 502
            retry = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
            assert retry.status_code == 201

    asyncio.run(scenario())


@pytest.mark.parametrize("enrolled", [True, False])
def test_course_practice_uses_only_authorized_material_for_selected_topic(provider, monkeypatch, enrolled):
    async def read(path, token):
        assert token == "student"
        if not enrolled:
            request = httpx.Request("GET", "http://courses.example")
            httpx.Response(403, request=request).raise_for_status()
        if path == "/courses/c1/materials":
            return [
                {"id": "m1", "title": "כן", "topic": {"id": "t1"}},
                {"id": "m2", "title": "אחר", "topic": {"id": "t2"}},
            ]
        assert path == "/courses/c1/materials/m1/text"
        return {"text": "תוכן הקורס המורשה"}

    monkeypatch.setattr(courses_client, "get", read)

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json={
                "course_id": "c1", "topic_id": "t1", "mode": "practice", "source": "course",
            })
            assert response.status_code == (201 if enrolled else 403)
            if enrolled:
                assert provider[0][1] == "כן\nתוכן הקורס המורשה"
            else:
                assert provider == []

    asyncio.run(scenario())


def test_request_limit_and_practice_expiry_use_server_time():
    now = [100.0]
    sessions = practice_service.PracticeSessions(clock=lambda: now[0])
    for _ in range(10):
        sessions.reserve_request(STUDENT)
    with pytest.raises(practice_service.TooManyRequests):
        sessions.reserve_request(STUDENT)
    now[0] += 60
    sessions.reserve_request(STUDENT)

    attempt = sessions.create(STUDENT, [practice_service.GeneratedQuestion(**row) for row in questions(5)])
    assert sessions.grade(attempt["id"], STUDENT, [1] * 5)["wrongAnswers"] == []
    now[0] += 7200
    with pytest.raises(practice_service.PracticeNotFound):
        sessions.grade(attempt["id"], STUDENT, [1] * 5)

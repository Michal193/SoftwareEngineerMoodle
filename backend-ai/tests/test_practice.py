import asyncio
import json
from uuid import UUID, uuid4

import httpx
import pytest

from app.api import practice_routes
from app.data import courses_client, practice_repository, supabase_client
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
    attempts = {}

    async def authenticate(token):
        return {"student": STUDENT, "different-student": OTHER_STUDENT}.get(token)

    async def generate(prompt, *, json_schema, source):
        outbound.append((prompt, source))
        count = 10 if "exactly 10 " in prompt else 5
        return json.dumps({"questions": questions(count)}, ensure_ascii=False)

    async def create(owner, course_id, topic_id, mode, source, items):
        assert owner
        assert (course_id, topic_id, source) == {
            "demo": ("software", "requirements" if mode == "practice" else None, "demo"),
            "course": ("c1", "t1", "course"),
        }[source]
        attempt_id = uuid4()
        attempts[attempt_id] = (owner, items)
        return attempt_id

    async def submit(attempt_id, owner, answers):
        assert isinstance(attempt_id, UUID)
        if attempts[attempt_id][0] != owner:
            raise practice_repository.PracticeNotFound
        count = len(attempts[attempt_id][1])
        if len(answers) != count:
            raise practice_repository.InvalidAnswers
        return {
            "correct": count - 2, "percentage": round((count - 2) * 100 / count),
            "wrongAnswers": [
                {"studentAnswer": "", "explanation": None},
                {"correctAnswer": "שתיים", "explanation": "הסבר 1"},
            ],
        }

    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_service.ai_service, "generate_text", generate)
    monkeypatch.setattr(practice_repository, "create_attempt", create)
    monkeypatch.setattr(practice_repository, "submit_attempt", submit)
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


def test_request_limit_uses_server_time():
    now = [100.0]
    limiter = practice_service.PracticeRateLimiter(clock=lambda: now[0])
    for _ in range(10):
        limiter.reserve_request(STUDENT)
    with pytest.raises(practice_service.TooManyRequests):
        limiter.reserve_request(STUDENT)
    now[0] += 60
    limiter.reserve_request(STUDENT)


def test_missing_practice_storage_never_returns_a_successful_attempt(provider, monkeypatch):
    async def unavailable(*args):
        raise practice_repository.PracticeStorageUnavailable

    monkeypatch.setattr(practice_repository, "create_attempt", unavailable)

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
        assert response.status_code == 503
        assert "questions" not in response.json()

    asyncio.run(scenario())


@pytest.mark.parametrize(("status", "code", "error"), [
    (403, "PT403", practice_repository.PracticeAccessDenied),
    (403, "42501", practice_repository.PracticeStorageUnavailable),
    (404, "PT404", practice_repository.PracticeNotFound),
    (404, "PGRST202", practice_repository.PracticeStorageUnavailable),
    (422, "PT422", practice_repository.InvalidAnswers),
])
def test_repository_sends_only_the_server_credential(monkeypatch, status, code, error):
    attempt_id = uuid4()

    def handle(request):
        assert request.url.path.endswith("/rpc/submit_practice_attempt")
        assert request.headers["Authorization"] == "Bearer private-practice-key"
        assert json.loads(request.content) == {
            "p_attempt_id": str(attempt_id), "p_user_id": str(STUDENT), "p_answers": [1] * 5,
        }
        return httpx.Response(status, json={"code": code})

    client_class = httpx.AsyncClient
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_AI_SERVICE_ROLE_KEY", "private-practice-key")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_class(
        transport=httpx.MockTransport(handle), **kw,
    ))
    with pytest.raises(error):
        asyncio.run(practice_repository.submit_attempt(attempt_id, STUDENT, [1] * 5))

@pytest.mark.parametrize(("detail_level", "expected_level"), [
    (None, "standard"),
    ("basic", "basic"),
    ("standard", "standard"),
    ("detailed", "detailed"),
])
def test_practice_detail_level_passes_matching_guidance_to_ai(provider, detail_level, expected_level):
    body = dict(PRACTICE)
    if detail_level is not None:
        body["detail_level"] = detail_level

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=body)
            assert response.status_code == 201, response.text
            assert len(provider) == 1
            prompt = provider[0][0]
            assert practice_service.DETAIL_LEVEL_GUIDANCE[expected_level] in prompt

    asyncio.run(scenario())


@pytest.mark.parametrize("invalid_level", ["expert", "", None])
def test_practice_rejects_invalid_detail_level(provider, invalid_level):
    async def scenario():
        async with http_client() as client:
            response = await client.post(
                f"{PATH}/attempts",
                headers=AUTH,
                json={**PRACTICE, "detail_level": invalid_level},
            )
            assert response.status_code == 422
            assert provider == []

    asyncio.run(scenario())

@pytest.mark.parametrize(("body", "expected_status"), [
    ({"course_id": "software", "mode": "practice"}, 422),
    ({"course_id": "software", "topic_id": "   ", "mode": "practice"}, 422),
    ({"course_id": "   ", "topic_id": "requirements", "mode": "practice"}, 422),
    ({"course_id": "unknown-course", "topic_id": "requirements", "mode": "practice"}, 404),
    ({"course_id": "software", "topic_id": "unknown-topic", "mode": "practice"}, 404),
])
def test_practice_validates_course_and_topic_before_calling_ai(provider, body, expected_status):
    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=body)
            assert response.status_code == expected_status
            assert provider == []

    asyncio.run(scenario())


def test_practice_gemini_integration_sends_prompt_schema_and_retries_503(monkeypatch):
    calls = []

    async def authenticate(token):
        return STUDENT if token == "student" else None

    async def create(owner, course_id, topic_id, mode, source, items):
        assert len(items) == 5
        return uuid4()

    def handle_gemini(request):
        calls.append(request)
        assert request.headers["x-goog-api-key"] == "test-gemini-key"
        assert request.url.path.endswith(":generateContent")
        payload = json.loads(request.content)
        instruction = payload["systemInstruction"]["parts"][0]["text"]
        assert "exactly 5 distinct multiple-choice questions in Hebrew" in instruction
        assert "דרישות ובדיקות" in payload["contents"][0]["parts"][0]["text"]
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        assert "responseJsonSchema" in payload["generationConfig"]
        if len(calls) == 1:
            return httpx.Response(503, json={"error": "temporarily unavailable"})
        body = json.dumps({"questions": questions(5)}, ensure_ascii=False)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": body}]}}]})

    client_class = httpx.AsyncClient
    monkeypatch.setenv("GOOGLE_AI_KEY", "test-gemini-key")
    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_repository, "create_attempt", create)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client_class(**kw) if "transport" in kw else client_class(
            transport=httpx.MockTransport(handle_gemini), **kw,
        ),
    )

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
            assert response.status_code == 201, response.text
            data = response.json()
            assert len(data["questions"]) == 5
            assert all(set(item) == {"id", "question", "options"} for item in data["questions"])
            assert len(calls) == 2

    asyncio.run(scenario())


def test_practice_returns_502_when_gemini_key_is_missing(monkeypatch):
    async def authenticate(token):
        return STUDENT if token == "student" else None

    monkeypatch.delenv("GOOGLE_AI_KEY", raising=False)
    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
            assert response.status_code == 502

    asyncio.run(scenario())


def test_practice_returns_504_on_gemini_timeout(monkeypatch):
    async def authenticate(token):
        return STUDENT if token == "student" else None

    async def slow_generate(*args, **kwargs):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(practice_routes, "rate_limiter", practice_service.PracticeRateLimiter())
    monkeypatch.setattr(supabase_client, "verified_user_id", authenticate)
    monkeypatch.setattr(practice_service.ai_service, "generate_text", slow_generate)

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
            assert response.status_code == 504

    asyncio.run(scenario())


@pytest.mark.parametrize("bad_questions", [
    questions(4),
    [{**questions(5)[0], "question": "שאלה זהה"} for _ in range(5)],
])
def test_practice_rejects_wrong_count_or_duplicate_questions_from_ai(provider, monkeypatch, bad_questions):
    async def bad_generation(*args, **kwargs):
        return json.dumps({"questions": bad_questions}, ensure_ascii=False)

    monkeypatch.setattr(practice_service.ai_service, "generate_text", bad_generation)

    async def scenario():
        async with http_client() as client:
            response = await client.post(f"{PATH}/attempts", headers=AUTH, json=PRACTICE)
            assert response.status_code == 502

    asyncio.run(scenario())
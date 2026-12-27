import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.data import courses_client, supabase_client
from unittest.mock import AsyncMock
from app.services import ai_service


@pytest.mark.parametrize(
    ("level", "instruction"),
    [
        ("short", "short, concise summary covering only the main ideas"),
        ("detailed", "detailed, structured summary with explanations of the main topics"),
        (None, "detailed, structured summary with explanations of the main topics"),
    ],
)
def test_summary_prompt_matches_detail_level(monkeypatch, level, instruction):
    monkeypatch.setenv("GOOGLE_AI_KEY", "test-key")
    demo_text = "טקסט הדגמה על פיתוח תוכנה."

    async def fake_post(self, url, *, json, **kwargs):
        prompt = json["systemInstruction"]["parts"][0]["text"]
        assert "in Hebrew" in prompt
        assert instruction in prompt
        assert json["contents"][0]["parts"][0]["text"] == demo_text
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"candidates": [{"content": {"parts": [
                {"text": "סיכום לבדיקה"},
                {"text": "נקודה נוספת"},
            ]}}]},
        )

    monkeypatch.setattr(ai_service.httpx.AsyncClient, "post", fake_post)
    body = {"text": demo_text}
    if level is not None:
        body["detail_level"] = level

    response = TestClient(app).post("/api/ai/summary", json=body)

    assert response.status_code == 200
    assert response.json() == {"summary": "סיכום לבדיקה\nנקודה נוספת"}


@pytest.mark.parametrize("level", ["", "medium", "SHORT", None, 2])
def test_invalid_detail_level_returns_422_without_calling_gemini(monkeypatch, level):
    async def unexpected_summary(*args):
        pytest.fail("Invalid detail level reached the summary service")

    monkeypatch.setattr(ai_service, "generate_summary", unexpected_summary)
    response = TestClient(app).post(
        "/api/ai/summary", json={"text": "Demo text", "detail_level": level}
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "detail_level"]


@pytest.mark.parametrize("enrolled", [True, False])
def test_course_summary_uses_the_same_authenticated_material_source(monkeypatch, enrolled):
    async def source(path, token):
        assert path == "/courses/lesson-course/materials/material-1/text"
        assert token == "verified-student-token"
        if not enrolled:
            request = httpx.Request("GET", "http://courses/lesson")
            response = httpx.Response(403, request=request)
            response.raise_for_status()
        return {"text": "חומר אמיתי שנשלף משירות הקורסים"}

    async def generate(text, detail_level):
        assert enrolled
        assert text == "חומר אמיתי שנשלף משירות הקורסים"
        assert detail_level == "short"
        return "סיכום קצר"

    save = AsyncMock()
    monkeypatch.setattr(supabase_client, "save_ai_summary", save)
    monkeypatch.setattr(courses_client, "get", source)
    monkeypatch.setattr(ai_service, "generate_summary", generate)
    response = TestClient(app).post(
        "/api/ai/summary/course", headers={"Authorization": "Bearer verified-student-token"},
        json={"course_id": "lesson-course", "material_id": "material-1", "detail_level": "short"},
    )
    assert response.status_code == (200 if enrolled else 403)
    if not enrolled:
        save.assert_not_awaited()
    else:
        save.assert_awaited_once_with(
            "verified-student-token", "חומר אמיתי שנשלף משירות הקורסים",
            response.json()["summary"], "short",
        )
        assert response.json() == {"summary": "סיכום קצר"}

@pytest.mark.parametrize("status", [201, 403, 503])
def test_authenticated_generation_saves_without_exposing_storage_errors(monkeypatch, status, caplog):
    monkeypatch.setenv("SUPABASE_URL", "https://storage.invalid")
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    monkeypatch.setattr(ai_service, "generate_summary", AsyncMock(return_value="generated"))
    calls = []

    async def post(self, url, *, headers, json):
        calls.append((url, headers, json))
        return httpx.Response(status, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    response = TestClient(app).post(
        "/api/ai/summary", headers={"Authorization": "Bearer student"},
        json={"text": "private source", "user_id": "ignored"},
    )
    assert response.json() == {"summary": "generated"}
    assert calls == [(
        "https://storage.invalid/rest/v1/ai_summaries",
        {"Authorization": "Bearer student", "apikey": "test-key", "Prefer": "return=minimal"},
        {"source_text": "private source", "summary": "generated", "detail_level": "detailed"},
    )]
    assert ("AI summary persistence failed" in caplog.text) == (status != 201)
    assert "private source" not in caplog.text


@pytest.mark.parametrize("result,token,status", [
    ("generated", False, 200), ("  ", True, 502), (TimeoutError(), True, 504),
])
def test_anonymous_or_failed_generation_is_not_saved(monkeypatch, result, token, status):
    save = AsyncMock()
    generate = AsyncMock(side_effect=result) if isinstance(result, Exception) else AsyncMock(return_value=result)
    monkeypatch.setattr(ai_service, "generate_summary", generate)
    monkeypatch.setattr(supabase_client, "save_ai_summary", save)
    response = TestClient(app).post(
        "/api/ai/summary", json={"text": "source"},
        headers={"Authorization": "Bearer student"} if token else {},
    )
    assert response.status_code == status
    save.assert_not_awaited()

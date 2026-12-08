import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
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
        prompt = json["contents"][0]["parts"][0]["text"]
        assert "in Hebrew" in prompt
        assert instruction in prompt
        assert prompt.endswith(demo_text)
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

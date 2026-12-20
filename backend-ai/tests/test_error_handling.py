"""Error handling tests for ai_service.generate_summary and POST /api/ai/summary.

Gemini is always mocked: no network access and no real API key are needed.
"""
import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_service

client = TestClient(app)

URL = "/api/ai/summary"


@pytest.fixture(autouse=True)
def fake_api_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_AI_KEY", "fake-key")


def mock_gemini(monkeypatch, status=200, error=None, **response_kwargs):
    """Replace the HTTP call to Gemini with a fake response or exception."""

    async def fake_post(self, url, **kwargs):
        if error:
            raise error
        request = httpx.Request("POST", url)
        return httpx.Response(status, request=request, **response_kwargs)

    monkeypatch.setattr(ai_service.httpx.AsyncClient, "post", fake_post)


def gemini_body(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def test_generate_summary_returns_gemini_text(monkeypatch):
    mock_gemini(monkeypatch, json=gemini_body("A summary"))

    assert asyncio.run(ai_service.generate_summary("Lesson")) == "A summary"


def test_generate_summary_without_api_key_raises(monkeypatch):
    monkeypatch.delenv("GOOGLE_AI_KEY")

    with pytest.raises(RuntimeError, match="GOOGLE_AI_KEY"):
        asyncio.run(ai_service.generate_summary("Lesson"))


def test_transient_unavailable_retries_once(monkeypatch):
    statuses = iter([503, 200])

    async def post(self, url, **kwargs):
        status = next(statuses)
        return httpx.Response(status, request=httpx.Request("POST", url), json=gemini_body("Recovered"))

    async def pause(delay):
        assert delay == 0.5

    monkeypatch.setattr(ai_service.httpx.AsyncClient, "post", post)
    monkeypatch.setattr(ai_service.asyncio, "sleep", pause)
    assert asyncio.run(ai_service.generate_summary("Lesson")) == "Recovered"


def test_summary_success(monkeypatch):
    mock_gemini(monkeypatch, json=gemini_body("A summary"))

    response = client.post(URL, json={"text": "Lesson"})

    assert response.status_code == 200
    assert response.json() == {"summary": "A summary"}


@pytest.mark.parametrize("text", ["", "   \n "])
def test_empty_text_returns_400(text):
    response = client.post(URL, json={"text": text})

    assert response.status_code == 400
    assert response.json()["detail"] == "Text cannot be empty"


@pytest.mark.parametrize("body", [{}, {"text": 123}, {"text": None}])
def test_invalid_request_format_returns_422(body):
    response = client.post(URL, json=body)

    assert response.status_code == 422


def test_timeout_returns_504(monkeypatch):
    mock_gemini(monkeypatch, error=httpx.ReadTimeout("timed out"))

    response = client.post(URL, json={"text": "Lesson"})

    assert response.status_code == 504
    assert response.json()["detail"] == "AI service timeout"


@pytest.mark.parametrize(
    "gemini",
    [
        {"error": httpx.ConnectError("connection failed")},
        {"status": 401, "json": {"error": "bad key"}},
        {"status": 500, "json": {"error": "server error"}},
        {"json": {}},
        {"json": {"candidates": []}},
        {"json": {"promptFeedback": {"blockReason": "SAFETY"}}},
        {"json": {"candidates": [{"finishReason": "SAFETY"}]}},
        {"content": b"not json"},
    ],
    ids=[
        "connection-error",
        "unauthorized",
        "server-error",
        "empty-response",
        "no-candidates",
        "blocked-prompt",
        "blocked-answer",
        "invalid-json",
    ],
)
def test_gemini_failure_returns_502(monkeypatch, gemini):
    mock_gemini(monkeypatch, **gemini)

    response = client.post(URL, json={"text": "Lesson"})

    assert response.status_code == 502
    assert response.json()["detail"] == "Failed to generate summary"

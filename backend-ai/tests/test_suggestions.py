import asyncio
import json

import httpx
import pytest

from app.services import ai_service, suggestions_service
from app.services.suggestions_service import SuggestionsUnavailable, parse_suggestions

GOOD = {"section": "Clarity", "problem": "p", "explanation": "e", "suggestion": "s"}


def run(submission="my answer", instructions="do it", criteria="Clarity", identifiers=()):
    return asyncio.run(suggestions_service.generate_suggestions(
        submission, instructions, criteria, list(identifiers)
    ))


def fake_ai(monkeypatch, answer=None, error=None):
    calls = []

    async def fake_generate_text(instruction, *, json_schema=None, source=None):
        calls.append((source, json_schema))
        if error:
            raise error
        return answer

    monkeypatch.setattr(ai_service, "generate_text", fake_generate_text)
    return calls


def test_returns_structured_suggestions(monkeypatch):
    calls = fake_ai(monkeypatch, json.dumps([GOOD]))
    assert run() == [GOOD]
    source, json_schema = calls[0]
    assert json_schema == suggestions_service.SUGGESTIONS_SCHEMA
    assert "my answer" in source and "do it" in source and "Clarity" in source


def test_works_with_the_real_ai_service(monkeypatch):
    """Only HTTP is faked, so a change in generate_text's signature breaks this test."""
    sent = {}

    async def fake_post(self, url, headers, json):
        sent.update(json)
        answer = {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}
        return httpx.Response(200, json=answer, request=httpx.Request("POST", url))

    monkeypatch.setenv("GOOGLE_AI_KEY", "test-key")
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    assert run() == []
    assert "my answer" in sent["contents"][0]["parts"][0]["text"]
    assert sent["generationConfig"]["responseMimeType"] == "application/json"


def test_student_identifiers_never_reach_the_ai(monkeypatch):
    calls = fake_ai(monkeypatch, "[]")
    run("Dana Levi 123456789 dana@x.com", identifiers=["Dana Levi"])
    prompt = calls[0][0]
    for secret in ("Dana", "Levi", "123456789", "dana@x.com"):
        assert secret not in prompt


def test_empty_list_means_nothing_to_improve(monkeypatch):
    fake_ai(monkeypatch, "[]")
    assert run() == []


@pytest.mark.parametrize("answer", [
    "not json",
    '{"problem": "p"}',
    '[{"problem": "p"}]',
    '["text"]',
    '[{"problem": " ", "explanation": "e", "suggestion": "s"}]',
])
def test_unusable_answer_is_an_error(monkeypatch, answer):
    fake_ai(monkeypatch, answer)
    with pytest.raises(SuggestionsUnavailable):
        run()


@pytest.mark.parametrize("error", [
    httpx.TimeoutException("slow"), RuntimeError("GOOGLE_AI_KEY is missing"), KeyError("candidates"),
])
def test_ai_failure_is_an_error(monkeypatch, error):
    fake_ai(monkeypatch, error=error)
    with pytest.raises(SuggestionsUnavailable):
        run()


@pytest.mark.parametrize("submission", ["", "   ", None, "x" * 50_001])
def test_invalid_submission_does_not_call_the_ai(monkeypatch, submission):
    calls = fake_ai(monkeypatch, "[]")
    with pytest.raises(ValueError):
        run(submission)
    assert calls == []


def test_parse_skips_bad_entries_and_limits_size():
    long = dict(GOOD, problem="a" * 5000, section=7)
    result = parse_suggestions(json.dumps([{"problem": "only"}, long] + [GOOD] * 30))
    assert len(result) == 20
    assert len(result[0]["problem"]) == 1000
    assert result[0]["section"] is None

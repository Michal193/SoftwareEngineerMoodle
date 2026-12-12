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

    async def fake_generate_text(prompt, json_output=False):
        calls.append((prompt, json_output))
        if error:
            raise error
        return answer

    monkeypatch.setattr(ai_service, "generate_text", fake_generate_text)
    return calls


def test_returns_structured_suggestions(monkeypatch):
    calls = fake_ai(monkeypatch, json.dumps([GOOD]))
    assert run() == [GOOD]
    prompt, json_output = calls[0]
    assert json_output is True
    assert "my answer" in prompt and "do it" in prompt and "Clarity" in prompt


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

import asyncio

import httpx
import pytest

from app.services import ai_service
from app.services.anonymization_service import anonymize, build_ai_review_input


@pytest.mark.parametrize("text, expected", [
    ("Write to dana.levi@acad.jct.ac.il now", "Write to [EMAIL] now"),
    ("ID: 123456789.", "ID: [ID]."),
    ("ת.ז 12345678-9", "ת.ז [ID]"),
    ("Call 050-1234567", "Call [PHONE]"),
    ("Call +972-50-123-4567", "Call [PHONE]"),
    ("Office 02-6751111", "Office [PHONE]"),
])
def test_removes_identifiers_found_by_format(text, expected):
    assert anonymize(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("By Dana Levi", "By [STUDENT]"),
    ("DANA wrote this", "[STUDENT] wrote this"),
    ("file Dana_Levi_hw1", "file [STUDENT]_[STUDENT]_hw1"),
])
def test_removes_student_name(text, expected):
    assert anonymize(text, ["Dana Levi"]) == expected


def test_removes_hebrew_name_with_prefix():
    assert anonymize("העבודה של רחל כהן ולרחל", ["רחל כהן"]) == "העבודה של [STUDENT] ול[STUDENT]"


@pytest.mark.parametrize("text, identifiers, expected", [
    ("tel 050.123.4567", [], "tel [PHONE]"),
    ("tel 050‑1234567", [], "tel [PHONE]"),
    ("by Levi", ["Dana Cohen-Levi"], "by [STUDENT]"),
    ("DanaLevi_hw", ["Dana Levi"], "[STUDENT]_hw"),
    ("דָּנָה כתבה", ["דנה"], "[STUDENT] כתבה"),
    ("ID 123 456 782", ["123456782"], "ID [STUDENT]"),
    ("ID 12345678", ["012345678"], "ID [STUDENT]"),
    ("pi is 3.141592653", [], "pi is 3.141592653"),
])
def test_less_common_writings(text, identifiers, expected):
    assert anonymize(text, identifiers) == expected


def test_keeps_normal_content():
    text = "In 2026 the array had 12345 items and Danaus is a butterfly."
    assert anonymize(text, ["Dana", "", None]) == text


def test_review_input_contains_only_allowed_fields():
    result = build_ai_review_input(
        "Dana Levi, 123456789: my answer", "Submit to dana@x.com", "Clarity", ["Dana Levi"]
    )
    assert result == {
        "submission_text": "[STUDENT], [ID]: my answer",
        "instructions": "Submit to [EMAIL]",
        "criteria": "Clarity",
    }


@pytest.mark.parametrize("empty", ["", "   ", None])
def test_review_input_rejects_empty_submission(empty):
    with pytest.raises(ValueError):
        build_ai_review_input(empty, "x", "y", [])


def test_ai_request_is_encrypted_and_key_is_not_in_url(monkeypatch):
    sent = {}

    async def fake_post(self, url, headers=None, json=None):
        sent.update(url=url, headers=headers)
        body = {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setenv("GOOGLE_AI_KEY", "test-key")
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    asyncio.run(ai_service.generate_summary("material"))

    assert sent["url"].startswith("https://generativelanguage.googleapis.com/")
    assert "test-key" not in sent["url"]
    assert sent["headers"]["x-goog-api-key"] == "test-key"


@pytest.mark.parametrize("written", [
    "12345678-1abc-4def-8123-052123456789",
    "12345678-1ABC-4DEF-8123-052123456789",
    "123456781abc4def8123052123456789",
    "file_12345678-1abc-4def-8123-052123456789.txt",
])
def test_removes_the_whole_student_uuid(written):
    # Digits inside a UUID can look like an ID number, so the UUID is removed as one piece.
    result = anonymize(written, ["12345678-1abc-4def-8123-052123456789"])

    assert result == ("file_[STUDENT].txt" if written.startswith("file_") else "[STUDENT]")

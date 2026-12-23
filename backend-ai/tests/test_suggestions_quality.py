"""Task 156 (US 85): validity of the AI format and of what the suggestions API returns.

The real parser and the real route run; only Supabase (httpx) is faked.
"""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app
from app.services.suggestions_service import parse_suggestions

client = TestClient(app)
AUTH = {"Authorization": "Bearer student-token"}
URL = "/api/ai/suggestions"
ROW = {
    "id": 1,
    "assignment_id": "a1",
    "submission_id": "s1",
    "section": None,
    "suggestion_text": "שורה ראשונה\nשורה שנייה",
}


def fake_supabase(monkeypatch, status=200, body=None):
    monkeypatch.setenv("SUPABASE_URL", "https://supabase.example")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")
    sent = []

    def get(url, *, headers, params, timeout):
        sent.append(params)
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(supabase_client.httpx, "get", get)
    return sent


def test_ai_format_keeps_only_the_expected_fields_in_hebrew():
    answer = json.dumps([{
        "section": "  הנמקה  ",
        "problem": " חסרה דוגמה ",
        "explanation": "בלי דוגמה הטענה לא ברורה",
        "suggestion": "להוסיף דוגמה",
        "score": 40,
        "student_name": "x",
    }], ensure_ascii=False)
    assert parse_suggestions(answer) == [{
        "section": "הנמקה",
        "problem": "חסרה דוגמה",
        "explanation": "בלי דוגמה הטענה לא ברורה",
        "suggestion": "להוסיף דוגמה",
    }]


def test_response_has_only_public_fields_and_is_not_cached(monkeypatch):
    fake_supabase(monkeypatch, body=[{**ROW, "user_id": "private", "is_published": True}])
    response = client.get(URL, headers=AUTH)
    assert response.status_code == 200
    assert response.json() == [ROW]
    assert response.headers["Cache-Control"] == "private, no-store"


def test_paging_is_sent_to_the_database(monkeypatch):
    sent = fake_supabase(monkeypatch, body=[])
    assert client.get(f"{URL}?limit=26&offset=25", headers=AUTH).status_code == 200
    assert sent[0]["limit"] == 26
    assert sent[0]["offset"] == 25


@pytest.mark.parametrize("query", [
    "limit=0", "limit=101", "offset=-1", "assignment_id=", f"submission_id={'x' * 101}",
])
def test_invalid_query_does_not_reach_the_database(monkeypatch, query):
    sent = fake_supabase(monkeypatch, body=[])
    assert client.get(f"{URL}?{query}", headers=AUTH).status_code == 422
    assert sent == []


@pytest.mark.parametrize("database_status,expected", [(401, 401), (403, 401), (500, 503)])
def test_database_errors(monkeypatch, database_status, expected):
    fake_supabase(monkeypatch, status=database_status, body={"message": "private detail"})
    response = client.get(URL, headers=AUTH)
    assert response.status_code == expected
    assert "private detail" not in response.text


def test_unexpected_database_answer_is_not_an_empty_success(monkeypatch):
    fake_supabase(monkeypatch, body={"message": "not a list"})
    assert client.get(URL, headers=AUTH).status_code == 503

from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app

client = TestClient(app)
SUMMARY_ID = UUID("8e83a337-b2e6-4f7f-994f-6bcc2ab380e0")
AUTH = {"Authorization": "Bearer student-token"}
METADATA = {
    "id": str(SUMMARY_ID),
    "course_name": "הנדסת תוכנה",
    "material_name": "מבוא",
    "detail_level": "short",
    "created_at": "2026-12-01T08:00:00Z",
}


@pytest.mark.parametrize("path", [
    "/summaries", f"/summaries/{SUMMARY_ID}",
    "/suggestions?assignment_id=assignment&submission_id=submission",
])
def test_requires_bearer_token(path):
    response = client.get(f"/api/ai{path}")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_list_uses_student_token_and_returns_only_metadata(monkeypatch):
    def read(table, token, params):
        assert table == "saved_summaries" and token == "student-token"
        assert params["offset"] == 25 and params["limit"] == 10
        assert params["order"] == "created_at.desc,id.desc"
        return [{**METADATA, "summary": "Full summary", "user_id": "Private owner ID"}]

    monkeypatch.setattr(supabase_client, "select_as_user", read)
    response = client.get("/api/ai/summaries?offset=25&limit=10", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json() == [METADATA]


@pytest.mark.parametrize("visible", [True, False])
def test_reopen_returns_summary_only_if_visible_through_rls(monkeypatch, visible):
    def read(table, token, params):
        assert table == "saved_summaries" and token == "student-token"
        assert params["id"] == f"eq.{SUMMARY_ID}"
        return [{**METADATA, "summary": "Saved content"}] if visible else []

    monkeypatch.setattr(supabase_client, "select_as_user", read)
    response = client.get(f"/api/ai/summaries/{SUMMARY_ID}", headers=AUTH)
    assert response.status_code == (200 if visible else 404)
    if visible:
        assert response.json()["summary"] == "Saved content"


def test_suggestions_use_public_key_student_jwt_and_published_filter(monkeypatch):
    url = "https://supabase.example"
    monkeypatch.setenv("SUPABASE_URL", url)
    monkeypatch.setenv("SUPABASE_KEY", "anon-key")

    def get(request_url, *, headers, params, timeout):
        assert request_url == f"{url}/rest/v1/improvement_suggestions"
        assert headers == {"apikey": "anon-key", "Authorization": "Bearer student-token"}
        assert params["is_published"] == "eq.true"
        assert params["assignment_id"] == "eq.a1"
        assert params["submission_id"] == "eq.s1"
        return httpx.Response(
            200, request=httpx.Request("GET", request_url), json=[],
        )

    monkeypatch.setattr(supabase_client.httpx, "get", get)
    response = client.get(
        "/api/ai/suggestions?assignment_id=a1&submission_id=s1", headers=AUTH,
    )
    assert response.status_code == 200
    assert response.json() == []


def test_storage_failure_is_not_an_empty_success(monkeypatch):
    def unavailable(*args):
        raise httpx.ConnectError("Private upstream detail")

    monkeypatch.setattr(supabase_client, "select_as_user", unavailable)
    response = client.get("/api/ai/summaries", headers=AUTH)
    assert response.status_code == 503
    assert response.json() == {"detail": "Student content unavailable"}


@pytest.mark.parametrize("source", ["demo", "course"])
def test_save_uses_student_jwt_and_stable_summary_id(monkeypatch, source):
    def save(selected, token, params):
        assert selected == source
        assert token == "student-token"
        assert params == {
            "p_id": str(SUMMARY_ID), "p_course_id": "c", "p_material_id": "m",
            "p_summary": "בדיקה", "p_detail_level": "short",
        }
        return SUMMARY_ID

    monkeypatch.setattr(supabase_client, "save_summary", save)
    response = client.post(f"/api/ai/summaries/{source}", headers=AUTH, json={
        "id": str(SUMMARY_ID), "course_id": "c", "material_id": "m",
        "summary": "בדיקה", "detail_level": "short",
    })
    assert response.status_code == 201
    assert response.json() == {"id": str(SUMMARY_ID)}

from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app

client = TestClient(app)
SUMMARY_ID = UUID("8e83a337-b2e6-4f7f-994f-6bcc2ab380e0")
AUTH = {"Authorization": "Bearer student-token"}
SAVE_BODY = {
    "id": str(SUMMARY_ID),
    "course_id": "c",
    "material_id": "m",
    "summary": "בדיקה",
    "detail_level": "short",
}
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


@pytest.mark.parametrize("source", ["demo", "course"])
def test_save_rejects_client_supplied_owner(monkeypatch, source):
    def unexpected_save(*args):
        pytest.fail("A request containing user_id reached storage")

    monkeypatch.setattr(supabase_client, "save_summary", unexpected_save)
    response = client.post(
        f"/api/ai/summaries/{source}", headers=AUTH, json={**SAVE_BODY, "user_id": str(SUMMARY_ID)}
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "user_id"]


def test_save_requires_bearer_token(monkeypatch):
    def unexpected_save(*args):
        pytest.fail("An anonymous request reached storage")

    monkeypatch.setattr(supabase_client, "save_summary", unexpected_save)
    response = client.post("/api/ai/summaries/course", json=SAVE_BODY)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("token", ["invalid-test-token", "expired-test-token"])
def test_summary_routes_reject_tokens_supabase_does_not_accept(monkeypatch, token):
    monkeypatch.setattr(supabase_client, "_config", lambda: ("https://supabase.invalid", "test-key"))
    calls = []

    def reject(url, *, headers, **kwargs):
        assert headers["Authorization"] == f"Bearer {token}"
        calls.append(url)
        return httpx.Response(401, request=httpx.Request("GET", url))

    monkeypatch.setattr(supabase_client.httpx, "get", reject)
    monkeypatch.setattr(supabase_client.httpx, "post", reject)
    headers = {"Authorization": f"Bearer {token}"}
    for response in (
        client.post("/api/ai/summaries/course", headers=headers, json=SAVE_BODY),
        client.get("/api/ai/summaries", headers=headers),
        client.get(f"/api/ai/summaries/{SUMMARY_ID}", headers=headers),
    ):
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert len(calls) == 3


def test_summary_lifecycle_is_isolated_across_accounts_and_sessions(monkeypatch):
    sessions = {"first-login": "account-a", "first-relogin": "account-a", "second-login": "account-b"}
    stored = {}
    monkeypatch.setattr(supabase_client, "_config", lambda: ("https://supabase.invalid", "test-key"))

    def account(headers):
        return sessions[headers["Authorization"].removeprefix("Bearer ")]

    def save(url, *, headers, json, **kwargs):
        assert url.endswith("/rpc/save_course_summary")
        assert "user_id" not in json and "p_user_id" not in json
        assert json["p_id"] == str(SUMMARY_ID)
        assert json["p_course_id"] == SAVE_BODY["course_id"]
        assert json["p_material_id"] == SAVE_BODY["material_id"]
        stored[json["p_id"]] = {
            **METADATA,
            "user_id": account(headers),
            "summary": json["p_summary"],
            "detail_level": json["p_detail_level"],
        }
        return httpx.Response(200, json=json["p_id"], request=httpx.Request("POST", url))

    def read(url, *, headers, params, **kwargs):
        assert url.endswith("/rest/v1/saved_summaries")
        rows = [
            row for row in stored.values()
            if row["user_id"] == account(headers)
            and ("id" not in params or params["id"] == f"eq.{row['id']}")
        ]
        return httpx.Response(200, json=rows, request=httpx.Request("GET", url))

    monkeypatch.setattr(supabase_client.httpx, "post", save)
    monkeypatch.setattr(supabase_client.httpx, "get", read)

    first = {"Authorization": "Bearer first-login"}
    listing = "/api/ai/summaries"
    detail = f"{listing}/{SUMMARY_ID}"
    response = client.post(f"{listing}/course", headers=first, json=SAVE_BODY)
    assert response.status_code == 201
    assert response.json() == {"id": str(SUMMARY_ID)}
    assert len(stored) == 1

    for headers in (first, {"Authorization": "Bearer first-relogin"}):
        response = client.get(listing, headers=headers)
        assert response.status_code == 200
        assert response.json() == [METADATA]
        response = client.get(detail, headers=headers)
        assert response.status_code == 200
        assert response.json() == {**METADATA, "summary": SAVE_BODY["summary"]}

    second = {"Authorization": "Bearer second-login"}
    response = client.get(listing, headers=second)
    assert response.status_code == 200
    assert response.json() == []
    assert client.get(detail, headers=second).status_code == 404

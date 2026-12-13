from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.saved_summaries import CourseMaterial, require_course_material
from app.data import saved_summaries
from app.main import app

URL = "/api/ai/summaries"
BODY = {
    "course_id": "course-1",
    "material_id": "material-1",
    "summary": "A generated summary",
    "detail_level": "short",
}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def database(monkeypatch):
    student_a, student_b = str(uuid4()), str(uuid4())
    sessions = {"student-a": student_a, "student-a-new": student_a, "student-b": student_b}
    rows = []
    monkeypatch.setattr(saved_summaries, "_config", lambda: ("https://supabase.invalid", "public-test-key"))
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "server-test-key")

    def get(url, *, headers, params=None, **kwargs):
        request = httpx.Request("GET", url)
        token = headers["Authorization"].removeprefix("Bearer ")
        user_id = sessions.get(token)
        if url.endswith("/auth/v1/user"):
            if not user_id:
                return httpx.Response(401, request=request)
            return httpx.Response(200, json={"id": user_id}, request=request)

        assert url.endswith("/rest/v1/saved_summaries")
        assert headers["apikey"] == "public-test-key"
        assert user_id and params["user_id"] == f"eq.{user_id}"
        matched = [row for row in rows if row["user_id"] == user_id]
        if "id" in params:
            matched = [row for row in matched if params["id"] == f"eq.{row['id']}"]
        offset = params.get("offset", 0)
        return httpx.Response(200, json=matched[offset:offset + params["limit"]], request=request)

    def post(url, *, headers, json, **kwargs):
        assert url.endswith("/rest/v1/saved_summaries")
        assert headers["Authorization"] == "Bearer server-test-key"
        row = {**json, "id": str(uuid4()), "created_at": "2026-12-13T09:00:00Z"}
        rows.append(row)
        return httpx.Response(201, json=[row], request=httpx.Request("POST", url))

    monkeypatch.setattr(saved_summaries.httpx, "get", get)
    monkeypatch.setattr(saved_summaries.httpx, "post", post)
    return rows


@pytest.fixture
def client(database):
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(require_course_material, None)


@pytest.mark.parametrize("token", [None, "expired"])
@pytest.mark.parametrize(("method", "path"), [("GET", ""), ("GET", "/00000000-0000-4000-8000-000000000001"), ("POST", "")])
def test_requires_authentication(client, token, method, path):
    headers = bearer(token) if token else {}
    kwargs = {"json": BODY} if method == "POST" else {}
    response = client.request(method, URL + path, headers=headers, **kwargs)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_save_is_blocked_until_course_contract_is_wired(client, database):
    response = client.post(URL, json=BODY, headers=bearer("student-a"))
    assert response.status_code == 503
    assert response.json()["detail"] == "Course material authorization unavailable"
    assert database == []


def test_denied_course_access_cannot_write(client, database):
    def deny_access():
        raise HTTPException(403, "Course access denied")

    app.dependency_overrides[require_course_material] = deny_access
    assert client.post(URL, json=BODY, headers=bearer("student-a")).status_code == 403
    assert database == []


@pytest.mark.parametrize("extra", [{"user_id": str(uuid4())}, {"course_name": "Untrusted title"}])
def test_rejects_client_supplied_identity_or_names(client, database, extra):
    response = client.post(URL, json={**BODY, **extra}, headers=bearer("student-a"))
    assert response.status_code == 422
    assert database == []


def test_save_list_and_read_are_isolated_across_users_and_sessions(client):
    app.dependency_overrides[require_course_material] = lambda: CourseMaterial("SQL", "Joins")
    results = []
    for token in ("student-a", "student-b"):
        response = client.post(URL, json=BODY, headers=bearer(token))
        assert response.status_code == 201
        item = response.json()
        assert "user_id" not in item
        assert item["course_name"] == "SQL"
        assert item["material_name"] == "Joins"
        assert item["created_at"] == "2026-12-13T09:00:00Z"
        assert item["summary"] == BODY["summary"]
        results.append(item)

    for token, own, foreign in (
        ("student-a-new", results[0], results[1]),
        ("student-b", results[1], results[0]),
    ):
        headers = bearer(token)
        assert client.get(URL, headers=headers).json() == [own]
        assert client.get(f"{URL}/{own['id']}", headers=headers).json() == own
        assert client.get(f"{URL}/{foreign['id']}", headers=headers).status_code == 404


def test_missing_write_credentials_does_not_report_success(client, database, monkeypatch):
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY")
    app.dependency_overrides[require_course_material] = lambda: CourseMaterial("SQL", "Joins")
    assert client.post(URL, json=BODY, headers=bearer("student-a")).status_code == 503
    assert database == []

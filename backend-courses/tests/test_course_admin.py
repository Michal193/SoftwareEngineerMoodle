"""AB#246, AB#255: course management endpoints. Supabase is replaced by a fake HTTP answer;
the rules themselves are tested in supabase/tests/admin_courses_test.sql."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer admin-token"}
LECTURER = "11111111-1111-4111-8111-111111111111"
BODY = {"title": "מבוא", "lecturer_id": LECTURER}
URL = "/api/courses/admin/courses"


@pytest.fixture
def supabase(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-test-key")
    state = {"answer": httpx.Response(200, json="course-9"), "calls": []}

    def post(url, **kwargs):
        state["calls"].append((url.rsplit("/", 1)[-1], kwargs["json"], kwargs["headers"]))
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        state["answer"].request = httpx.Request("POST", url)
        return state["answer"]
    monkeypatch.setattr(httpx, "post", post)
    return state


def rule(code):
    return httpx.Response(400, json={"code": "P0001", "message": code})


def test_create_with_active_lecturer_uses_the_admins_own_token(supabase):
    response = client.post(URL, headers=AUTH, json=BODY)
    assert response.status_code == 201 and response.json() == {"id": "course-9"}
    name, params, headers = supabase["calls"][0]
    assert name == "admin_save_course"
    assert params == {"p_course_id": None, "p_title": "מבוא", "p_lecturer_id": LECTURER}
    assert headers["Authorization"] == "Bearer admin-token" and headers["apikey"] == "anon-test-key"


def test_update_sends_the_course_id(supabase):
    assert client.put(f"{URL}/course-9", headers=AUTH, json=BODY).status_code == 200
    assert supabase["calls"][0][1]["p_course_id"] == "course-9"


@pytest.mark.parametrize("method, url", [("post", URL), ("put", f"{URL}/course-9")])
@pytest.mark.parametrize("code, status", [("LECTURER_INACTIVE", 409), ("LECTURER_NOT_FOUND", 404),
                                          ("COURSE_NOT_FOUND", 404), ("MULTIPLE_LECTURERS", 409),
                                          ("INVALID_TITLE", 422)])
def test_refused_save_returns_a_clear_code(supabase, method, url, code, status):
    supabase["answer"] = rule(code)
    response = getattr(client, method)(url, headers=AUTH, json=BODY)
    assert response.status_code == status
    assert response.json()["detail"]["code"] == code and response.json()["detail"]["message"]


@pytest.mark.parametrize("call", [lambda h: client.get(URL, headers=h), lambda h: client.post(URL, headers=h, json=BODY),
                                  lambda h: client.put(f"{URL}/x", headers=h, json=BODY),
                                  lambda h: client.get("/api/courses/admin/lecturers", headers=h)])
def test_every_endpoint_needs_a_signed_in_admin(supabase, call):
    assert call({}).status_code == 401
    assert supabase["calls"] == []
    supabase["answer"] = httpx.Response(401, json={"message": "JWT expired"})
    assert call(AUTH).status_code == 401
    supabase["answer"] = httpx.Response(403, json={"code": "42501", "message": "private"})
    response = call(AUTH)
    assert response.status_code == 403 and "private" not in response.text


@pytest.mark.parametrize("body", [{"title": "x"}, {"title": "x", "lecturer_id": "not-an-id"},
                                  {**BODY, "status": "active"}])
def test_invalid_body_is_not_sent(supabase, body):
    assert client.post(URL, headers=AUTH, json=body).status_code == 422
    assert supabase["calls"] == []


@pytest.mark.parametrize("answer", [httpx.ConnectError("private"), rule("private detail"), httpx.Response(200, text="private"),
                                    httpx.Response(500, json={"message": "private"})])
def test_failures_do_not_expose_internal_text(supabase, answer):
    supabase["answer"] = answer
    response = client.get(URL, headers=AUTH)
    assert response.status_code == 502 and "private" not in response.text


def test_not_configured_is_503(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    assert client.get(URL, headers=AUTH).status_code == 503


def test_lists(supabase):
    supabase["answer"] = httpx.Response(200, json=[{"id": LECTURER, "name": "דנה לוי", "email": "d@example.test"}])
    assert client.get("/api/courses/admin/lecturers", headers=AUTH).json()[0]["name"] == "דנה לוי"
    course = {"id": "c1", "title": "מבוא", "lecturers": [{"id": LECTURER, "name": "דנה לוי", "active": False}]}
    supabase["answer"] = httpx.Response(200, json=[course])
    assert client.get(URL, headers=AUTH).json() == [course]

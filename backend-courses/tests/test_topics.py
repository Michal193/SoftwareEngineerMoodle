import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app
from app.api.routes import get_current_lecturer, get_current_user
from app.services import authorization_service

@pytest.fixture
def authorized_lecturer_client(monkeypatch):
    app.dependency_overrides.clear()
    lecturer = authorization_service.LecturerPrincipal(
        lecturer_id="lecturer-1",
        access_token="lecturer-token",
    )
    app.dependency_overrides[get_current_lecturer] = lambda: lecturer
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda lecturer_id, course_id, access_token: lecturer_id == "lecturer-1",
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def member_client(monkeypatch):
    """A signed-in user who belongs to the course."""
    app.dependency_overrides.clear()
    user = authorization_service.UserPrincipal("user-1", "user-token")
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(
        authorization_service,
        "verify_course_membership",
        lambda user, course_id: course_id == "course-1",
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_select_sends_supabase_auth_headers(monkeypatch):
    expected_key = "test-supabase-key"
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return []

    def fake_get(url, headers, timeout):
        captured["headers"] = headers
        return FakeResponse()

    monkeypatch.setattr(
        supabase_client,
        "_config",
        lambda: ("https://example.com", expected_key),
    )
    monkeypatch.setattr(supabase_client.httpx, "get", fake_get)

    assert supabase_client.select("topics") == []
    assert captured["headers"]["apikey"] == expected_key
    assert captured["headers"]["Authorization"] == f"Bearer {expected_key}"


def test_create_topic(authorized_lecturer_client, monkeypatch):
    expected = {
        "id": "topic-1",
        "course_id": "course-1",
        "title": "Introduction",
        "created_at": "2026-11-30T12:00:00Z",
    }

    def fake_insert(table, row, access_token):
        assert access_token == "lecturer-token"
        assert table == "topics"
        assert row == {"course_id": "course-1", "title": "Introduction"}
        return [expected]

    def fake_select(table, query, access_token):
        assert table == "topics"
        assert query == "select=title&course_id=eq.course-1"
        return []

    monkeypatch.setattr(supabase_client, "insert", fake_insert)
    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = authorized_lecturer_client.post(
        "/api/courses/course-1/topics",
        json={"title": "Introduction"},
    )

    assert response.status_code == 201
    assert response.json() == expected


@pytest.mark.parametrize("title", ["", "   "])
def test_create_topic_rejects_empty_title(authorized_lecturer_client, title):
    response = authorized_lecturer_client.post(
        "/api/courses/course-1/topics",
        json={"title": title},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "חובה להזין שם לנושא"


def test_create_topic_rejects_case_insensitive_trimmed_duplicate(
    authorized_lecturer_client,
    monkeypatch,
):
    def fake_select(table, query, access_token):
        assert table == "topics"
        assert query == "select=title&course_id=eq.course-1"
        return [{"title": "  Introduction  "}]

    def unexpected_insert(*args, **kwargs):
        pytest.fail("Duplicate topic should not be inserted")

    monkeypatch.setattr(supabase_client, "select", fake_select)
    monkeypatch.setattr(supabase_client, "insert", unexpected_insert)

    response = authorized_lecturer_client.post(
        "/api/courses/course-1/topics",
        json={"title": " introduction "},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "כבר קיים נושא בשם זה בקורס"


def test_list_topics(member_client, monkeypatch):
    expected = [
        {
            "id": "topic-1",
            "course_id": "course-1",
            "title": "Introduction",
            "created_at": "2026-11-30T12:00:00Z",
        }
    ]

    def fake_select(table, query, access_token):
        assert access_token == "user-token"
        assert table == "topics"
        assert query == (
            "select=%2A&course_id=eq.course-1&order=created_at.asc"
        )
        return expected

    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = member_client.get("/api/courses/course-1/topics")

    assert response.status_code == 200
    assert response.json() == expected


def test_list_materials(member_client, monkeypatch):
    expected = [
        {
            "id": "material-1",
            "course_id": "course-1",
            "topic_id": "topic-1",
            "title": "Lecture slides",
            "file_name": "slides.pdf",
            "file_url": "https://example.com/slides.pdf",
            "created_at": "2026-11-30T12:00:00Z",
        }
    ]

    def fake_select(table, query, access_token):
        assert access_token == "user-token"
        assert table == "materials"
        assert query == (
            "select=%2A&course_id=eq.course-1&order=created_at.asc"
        )
        return expected

    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = member_client.get("/api/courses/course-1/materials")

    assert response.status_code == 200
    assert response.json() == expected


def test_assign_topic_to_material(authorized_lecturer_client, monkeypatch):
    expected = {
        "id": "material-1",
        "course_id": "course-1",
        "topic_id": "topic-1",
        "title": "Lecture slides",
        "file_name": "slides.pdf",
        "file_url": "https://example.com/slides.pdf",
        "created_at": "2026-11-30T12:00:00Z",
    }
    material_before_update = {**expected, "topic_id": None}

    def fake_select(table, query, access_token):
        if table == "materials":
            assert query == "select=%2A&id=eq.material-1"
            return [material_before_update]
        assert table == "topics"
        assert query == "select=%2A&id=eq.topic-1&course_id=eq.course-1"
        return [{"id": "topic-1", "course_id": "course-1"}]

    def fake_update(table, row, query, access_token):
        assert access_token == "lecturer-token"
        assert table == "materials"
        assert row == {"topic_id": "topic-1"}
        assert query == "id=eq.material-1"
        return [expected]

    monkeypatch.setattr(supabase_client, "select", fake_select)
    monkeypatch.setattr(supabase_client, "update", fake_update)

    response = authorized_lecturer_client.patch(
        "/api/courses/materials/material-1/topic",
        json={"topic_id": "topic-1"},
    )

    assert response.status_code == 200
    assert response.json() == expected


@pytest.mark.parametrize(
    ("missing", "expected_detail"),
    [
        ("topic", "הנושא המבוקש לא נמצא"),
        ("material", "חומר הלימוד לא נמצא"),
    ],
)
def test_assign_topic_returns_404_for_missing_records(
    authorized_lecturer_client,
    monkeypatch,
    missing,
    expected_detail,
):
    def fake_select(table, query, access_token):
        if table == "materials":
            return [] if missing == "material" else [
                {
                    "id": "material-1",
                    "course_id": "course-1",
                    "topic_id": None,
                    "title": "Lecture slides",
                    "file_name": "slides.pdf",
                    "file_url": "https://example.com/slides.pdf",
                    "created_at": "2026-11-30T12:00:00Z",
                }
            ]
        return []

    def unexpected_update(*args, **kwargs):
        pytest.fail("Material should not be updated for a missing record")

    monkeypatch.setattr(supabase_client, "select", fake_select)
    monkeypatch.setattr(supabase_client, "update", unexpected_update)

    response = authorized_lecturer_client.patch(
        "/api/courses/materials/material-1/topic",
        json={"topic_id": "topic-1"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == expected_detail


def test_assign_topic_rejects_empty_topic_id(authorized_lecturer_client):
    response = authorized_lecturer_client.patch(
        "/api/courses/materials/material-1/topic",
        json={"topic_id": "   "},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "חובה לבחור נושא תקין"


@pytest.mark.parametrize("method,path,payload", [
    ("post", "/api/courses/course-1/topics", {"title": "Introduction"}),
    ("patch", "/api/courses/materials/material-1/topic", {"topic_id": "topic-1"}),
])
def test_write_endpoints_require_authentication(method, path, payload):
    response = getattr(TestClient(app), method)(path, json=payload)

    assert response.status_code == 401


@pytest.mark.parametrize("method,path,payload", [
    ("post", "/api/courses/course-1/topics", {"title": "Introduction"}),
    ("patch", "/api/courses/materials/material-1/topic", {"topic_id": "topic-1"}),
])
def test_write_endpoints_fail_closed_when_auth_provider_is_unavailable(
    monkeypatch,
    method,
    path,
    payload,
):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    app.dependency_overrides.clear()
    response = getattr(TestClient(app), method)(
        path,
        json=payload,
        headers={"Authorization": "Bearer valid-token"},
    )

    assert response.status_code == 503


def test_non_lecturer_cannot_create_topic(monkeypatch):
    app.dependency_overrides.clear()
    lecturer = authorization_service.LecturerPrincipal("student-1", "student-token")
    app.dependency_overrides[get_current_lecturer] = lambda: lecturer
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        supabase_client,
        "insert",
        lambda *args, **kwargs: pytest.fail("Unauthorized topic creation reached Supabase"),
    )

    response = TestClient(app).post(
        "/api/courses/course-1/topics",
        json={"title": "Introduction"},
    )
    app.dependency_overrides.clear()

    assert response.status_code == 403


def test_non_lecturer_cannot_assign_material_topic(monkeypatch):
    app.dependency_overrides.clear()
    lecturer = authorization_service.LecturerPrincipal("student-1", "student-token")
    app.dependency_overrides[get_current_lecturer] = lambda: lecturer
    monkeypatch.setattr(authorization_service, "verify_lecturer_course_access", lambda *_: False)
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda table, query, access_token: (
            [{"id": "material-1", "course_id": "course-1"}]
            if table == "materials"
            else pytest.fail("Unauthorized assignment should not look up a topic")
        ),
    )
    monkeypatch.setattr(
        supabase_client,
        "update",
        lambda *args, **kwargs: pytest.fail("Unauthorized assignment reached update"),
    )

    response = TestClient(app).patch(
        "/api/courses/materials/material-1/topic",
        json={"topic_id": "topic-1"},
    )
    app.dependency_overrides.clear()

    assert response.status_code == 403


def test_lecturer_authorization_provider_unavailable_fails_closed(
    monkeypatch,
    authorized_lecturer_client,
):
    monkeypatch.setattr(
        authorization_service,
        "verify_lecturer_course_access",
        lambda *_: (_ for _ in ()).throw(
            authorization_service.EnrollmentAuthorizationUnavailable()
        ),
    )
    monkeypatch.setattr(
        supabase_client,
        "insert",
        lambda *args, **kwargs: pytest.fail("Unavailable authorization reached Supabase"),
    )

    response = authorized_lecturer_client.post(
        "/api/courses/course-1/topics",
        json={"title": "Introduction"},
    )

    assert response.status_code == 503

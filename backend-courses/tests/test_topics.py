import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app

client = TestClient(app)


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


def test_create_topic(monkeypatch):
    expected = {
        "id": "topic-1",
        "course_id": "course-1",
        "title": "Introduction",
        "created_at": "2026-11-30T12:00:00Z",
    }

    def fake_insert(table, row):
        assert table == "topics"
        assert row == {"course_id": "course-1", "title": "Introduction"}
        return [expected]

    def fake_select(table, query):
        assert table == "topics"
        assert query == "select=title&course_id=eq.course-1"
        return []

    monkeypatch.setattr(supabase_client, "insert", fake_insert)
    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = client.post(
        "/api/courses/course-1/topics",
        json={"title": "Introduction"},
    )

    assert response.status_code == 201
    assert response.json() == expected


@pytest.mark.parametrize("title", ["", "   "])
def test_create_topic_rejects_empty_title(title):
    response = client.post(
        "/api/courses/course-1/topics",
        json={"title": title},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "חובה להזין שם לנושא"


def test_create_topic_rejects_case_insensitive_trimmed_duplicate(monkeypatch):
    def fake_select(table, query):
        assert table == "topics"
        assert query == "select=title&course_id=eq.course-1"
        return [{"title": "  Introduction  "}]

    def unexpected_insert(*args, **kwargs):
        pytest.fail("Duplicate topic should not be inserted")

    monkeypatch.setattr(supabase_client, "select", fake_select)
    monkeypatch.setattr(supabase_client, "insert", unexpected_insert)

    response = client.post(
        "/api/courses/course-1/topics",
        json={"title": " introduction "},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "כבר קיים נושא בשם זה בקורס"


def test_list_topics(monkeypatch):
    expected = [
        {
            "id": "topic-1",
            "course_id": "course-1",
            "title": "Introduction",
            "created_at": "2026-11-30T12:00:00Z",
        }
    ]

    def fake_select(table, query):
        assert table == "topics"
        assert query == (
            "select=%2A&course_id=eq.course-1&order=created_at.asc"
        )
        return expected

    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = client.get("/api/courses/course-1/topics")

    assert response.status_code == 200
    assert response.json() == expected


def test_list_materials(monkeypatch):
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

    def fake_select(table, query):
        assert table == "materials"
        assert query == (
            "select=%2A&course_id=eq.course-1&order=created_at.asc"
        )
        return expected

    monkeypatch.setattr(supabase_client, "select", fake_select)

    response = client.get("/api/courses/course-1/materials")

    assert response.status_code == 200
    assert response.json() == expected


def test_assign_topic_to_material(monkeypatch):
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

    def fake_select(table, query):
        if table == "materials":
            assert query == "select=%2A&id=eq.material-1"
            return [material_before_update]
        assert table == "topics"
        assert query == "select=%2A&id=eq.topic-1&course_id=eq.course-1"
        return [{"id": "topic-1", "course_id": "course-1"}]

    def fake_update(table, row, query):
        assert table == "materials"
        assert row == {"topic_id": "topic-1"}
        assert query == "id=eq.material-1"
        return [expected]

    monkeypatch.setattr(supabase_client, "select", fake_select)
    monkeypatch.setattr(supabase_client, "update", fake_update)

    response = client.patch(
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
    monkeypatch,
    missing,
    expected_detail,
):
    def fake_select(table, query):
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

    response = client.patch(
        "/api/courses/materials/material-1/topic",
        json={"topic_id": "topic-1"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == expected_detail


def test_assign_topic_rejects_empty_topic_id():
    response = client.patch(
        "/api/courses/materials/material-1/topic",
        json={"topic_id": "   "},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "חובה לבחור נושא תקין"

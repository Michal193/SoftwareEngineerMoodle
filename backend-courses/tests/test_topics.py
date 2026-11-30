import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app

client = TestClient(app)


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

    monkeypatch.setattr(supabase_client, "insert", fake_insert)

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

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

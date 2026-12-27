from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app

STUDENT = str(uuid4())
COURSE = "course-test"
AUTH = {"Authorization": "Bearer student-token"}
BASE = "/api/courses/student/courses"


@pytest.mark.parametrize("enrolled", [True, False])
def test_material_text_requires_enrollment_before_touching_storage(monkeypatch, enrolled):
    signed = "https://test.supabase.example/storage/v1/object/sign/course-materials/lesson.txt"
    calls = []
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda token: STUDENT)

    def select(table, token, params):
        assert table == "course_memberships" and token == "student-token"
        assert params["course_id"] == f"eq.{COURSE}" and params["role"] == "eq.student"
        assert params["user_id"] == f"eq.{STUDENT}"
        return [{"course_id": COURSE}] if enrolled else []

    def get_material(material_id, course_id, access_token):
        calls.append(("metadata", material_id, course_id))
        return {"file_name": "lesson.txt", "storage_path": "lesson.txt"}

    def sign(path, expires_in, token):
        calls.append(("sign", path))
        assert token == "student-token"
        return signed

    def download(url, limit):
        calls.append(("download", url))
        return "חומר לקורס".encode()

    monkeypatch.setattr(supabase_client, "select_as_user", select)
    monkeypatch.setattr(supabase_client, "get_material", get_material)
    monkeypatch.setattr(supabase_client, "create_signed_material_url", sign)
    monkeypatch.setattr(supabase_client, "download_material_bytes", download)
    response = TestClient(app).get(f"{BASE}/{COURSE}/materials/m1/text", headers=AUTH)
    assert response.status_code == (200 if enrolled else 403)
    if enrolled:
        assert calls == [("metadata", "m1", COURSE), ("sign", "lesson.txt"), ("download", signed)]
        assert response.json() == {"text": "חומר לקורס"}
        assert response.headers["Cache-Control"] == "private, no-store"
    else:
        assert calls == []


def test_course_list_checks_identity_and_requests_only_student_memberships(monkeypatch):
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda token: STUDENT)

    def select(table, token, params):
        assert table == "course_catalog" and token == "student-token"
        assert params["course_memberships.role"] == "eq.student"
        return [{"id": COURSE, "title": "מבוא", "course_memberships": [{"role": "student"}]}]

    monkeypatch.setattr(supabase_client, "select_as_user", select)
    response = TestClient(app).get(BASE, headers=AUTH)
    assert response.status_code == 200
    assert response.json() == [{"id": COURSE, "title": "מבוא"}]


def test_storage_download_stops_at_the_configured_byte_limit(monkeypatch):
    def content():
        yield b"1234"
        yield b"5678"

    class WithChunks:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def raise_for_status(self):
            return None

        def iter_bytes(self, *, chunk_size):
            return content()

    monkeypatch.setattr(httpx, "stream", lambda *args, **kwargs: WithChunks())
    with pytest.raises(supabase_client.MaterialFileTooLarge):
        supabase_client.download_material_bytes("https://test.example/signed", 7)

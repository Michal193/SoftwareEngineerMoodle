"""Task 162 (US 87): the approval workflow through the real API, service and repository.

Only Supabase is faked, and this fake keeps what was saved. Who can SEE a feedback is
decided by the database: see supabase/tests/ai_feedback_workflow_test.sql.
"""
import httpx
import pytest

from tests.test_feedback import AUTH, FakeSupabase, client

URL = "/api/ai/feedback/1"
EDIT = {"feedback_text": "Lecturer version", "score": 85}


class SavingSupabase(FakeSupabase):
    def __init__(self):
        super().__init__()
        self.read_tokens = []

    def get(self, url, headers=None, params=None, timeout=None):
        if "/rest/v1/" in url:
            self.read_tokens.append(headers["Authorization"])
        return super().get(url, headers=headers, params=params, timeout=timeout)

    def write(self, body):
        response = super().write(body)
        if self.write_status == 200 and self.saved:
            self.rows[0].update(body)
        return response


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://supabase")
    monkeypatch.setenv("SUPABASE_KEY", "anon")
    fake = SavingSupabase()

    async def async_get(self, url, headers=None):
        return fake.get(url, headers=headers)

    monkeypatch.setattr(httpx.AsyncClient, "get", async_get)
    for name in ("get", "post", "patch"):
        monkeypatch.setattr(httpx, name, getattr(fake, name))
    return fake


def saved(db):
    return {key: db.rows[0][key] for key in ("feedback_text", "score", "status")}


def test_edit_then_approve_keeps_the_lecturer_version(db):
    assert client.patch(URL, json=EDIT, headers=AUTH).status_code == 200
    assert saved(db) == {**EDIT, "status": "pending"}

    assert client.post(f"{URL}/approve", headers=AUTH).status_code == 200

    body = client.get(URL, headers=AUTH).json()
    assert (body["feedback_text"], body["score"], body["status"]) == ("Lecturer version", 85, "approved")


def test_approved_version_cannot_be_changed_afterwards(db):
    client.patch(URL, json=EDIT, headers=AUTH)
    client.post(f"{URL}/approve", headers=AUTH)

    assert client.patch(URL, json={"score": 0}, headers=AUTH).status_code == 409
    assert saved(db) == {**EDIT, "status": "approved"}


def test_student_cannot_change_or_publish(db):
    db.staff = False
    before = saved(db)

    assert client.patch(URL, json=EDIT, headers=AUTH).status_code == 403
    assert client.post(f"{URL}/approve", headers=AUTH).status_code == 403
    assert saved(db) == before


def test_failed_save_keeps_the_previous_version(db):
    before = saved(db)
    db.write_status = 500

    assert client.patch(URL, json=EDIT, headers=AUTH).status_code == 502
    assert saved(db) == before


def test_reading_uses_the_users_own_token_so_rls_applies(db):
    client.get("/api/ai/feedback", headers=AUTH)
    client.get(URL, headers=AUTH)

    assert db.read_tokens == ["Bearer good-token"] * 2

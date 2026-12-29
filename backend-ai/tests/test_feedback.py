"""Task 157 & 163: the real routes, service and repository; only Supabase (httpx) is faked."""
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer good-token"}
STUDENT_ID = "11111111-1111-1111-1111-111111111111"
USER_ID = "22222222-2222-2222-2222-222222222222"
DRAFT = {
    "student_id": STUDENT_ID,
    "course_id": "course-a",
    "assignment_id": "a1",
    "submission_id": "s1",
    "feedback_text": "Good work",
}


class FakeSupabase:
    def __init__(self):
        self.staff = True
        self.rows = [
            {
                "id": 1,
                "course_id": "course-a",
                "status": "pending",
                "score": 80,
                "feedback_text": "draft",
            }
        ]
        self.submission_feedback_rows = []
        self.attachment_rows = []
        self.staff_checks = []
        self.writes = []
        self.write_status = 200
        self.saved = True

    def reply(self, status, body):
        return httpx.Response(status, json=body, request=httpx.Request("GET", "http://supabase"))

    def get(self, url, headers=None, params=None, timeout=None):
        if url.endswith("/auth/v1/user"):
            ok = headers["Authorization"] == "Bearer good-token"
            return self.reply(200 if ok else 401, {"id": USER_ID})
        assert headers["Authorization"] == "Bearer good-token"  # RLS needs the user's token
        params = params or {}

        if url.endswith("/rest/v1/submission_feedback"):
            rows = list(self.submission_feedback_rows)
            for key in ("assignment_id", "student_id", "submission_id"):
                wanted = params.get(key)
                if wanted:
                    rows = [r for r in rows if f"eq.{r.get(key)}" == wanted]
            return self.reply(200, rows)

        if url.endswith("/rest/v1/feedback_attachments"):
            feedback_id_filter = str(params.get("feedback_id", ""))
            wanted_ids = {int(m) for m in re.findall(r"\d+", feedback_id_filter)}
            rows = [
                r
                for r in self.attachment_rows
                if not wanted_ids or r.get("feedback_id") in wanted_ids
            ]
            return self.reply(200, rows)

        wanted = params.get("id")
        return self.reply(200, [r for r in self.rows if wanted in (None, f"eq.{r['id']}")])

    def post(self, url, headers=None, json=None, timeout=None):
        if url.endswith("/rpc/is_course_staff"):
            self.staff_checks.append(json["p_course_id"])
            return self.reply(200, self.staff)
        return self.write(json)

    def patch(self, url, headers=None, params=None, json=None, timeout=None):
        return self.write(json)

    def write(self, body):
        self.writes.append(body)
        return self.reply(self.write_status, [{**self.rows[0], **body}] if self.saved else [])


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "http://supabase")
    monkeypatch.setenv("SUPABASE_KEY", "anon")
    fake = FakeSupabase()

    async def async_get(self, url, headers=None):
        return fake.get(url, headers=headers)

    monkeypatch.setattr(httpx.AsyncClient, "get", async_get)
    for name in ("get", "post", "patch"):
        monkeypatch.setattr(httpx, name, getattr(fake, name))
    return fake


def test_create_draft(db):
    r = client.post("/api/ai/feedback", json=DRAFT, headers=AUTH)
    assert r.status_code == 201
    assert db.writes == [{**DRAFT, "score": None}]


def test_list_and_get(db):
    assert client.get("/api/ai/feedback?status=pending", headers=AUTH).json()[0]["id"] == 1
    assert client.get("/api/ai/feedback/1", headers=AUTH).status_code == 200
    assert client.get("/api/ai/feedback/2", headers=AUTH).status_code == 404


def test_edit_and_approve(db):
    assert client.patch("/api/ai/feedback/1", json={"score": 95}, headers=AUTH).status_code == 200
    assert client.post("/api/ai/feedback/1/approve", headers=AUTH).json()["status"] == "approved"
    assert db.writes == [{"score": 95}, {"status": "approved"}]


def test_reject(db):
    assert client.post("/api/ai/feedback/1/reject", headers=AUTH).json()["status"] == "rejected"
    assert db.writes == [{"status": "rejected"}]


def test_draft_for_a_student_not_enrolled_in_the_course(db):
    db.write_status = 403  # what Supabase answers when the insert policy refuses the row
    r = client.post("/api/ai/feedback", json=DRAFT, headers=AUTH)
    assert r.status_code == 403
    assert "enrolled" in r.json()["detail"]


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer bad"}, {"Authorization": "good-token"}])
def test_login_required(db, headers):
    assert client.get("/api/ai/feedback", headers=headers).status_code == 401
    assert client.post("/api/ai/feedback/1/approve", headers=headers).status_code == 401
    assert db.writes == []


def test_student_cannot_write(db):
    db.staff = False
    for r in (
        client.post("/api/ai/feedback", json=DRAFT, headers=AUTH),
        client.patch("/api/ai/feedback/1", json={"score": 100}, headers=AUTH),
        client.post("/api/ai/feedback/1/approve", headers=AUTH),
        client.post("/api/ai/feedback/1/reject", headers=AUTH),
    ):
        assert r.status_code == 403
    assert db.writes == []


def test_staff_is_checked_against_the_course_of_the_feedback(db):
    client.post("/api/ai/feedback/1/approve", headers=AUTH)
    assert db.staff_checks == ["course-a"]


def test_feedback_of_another_course_is_hidden(db):
    db.rows = []  # RLS returns nothing to staff of another course
    assert client.get("/api/ai/feedback/1", headers=AUTH).status_code == 404
    assert client.post("/api/ai/feedback/1/approve", headers=AUTH).status_code == 404
    assert db.writes == []


def test_draft_needs_a_course(db):
    body = {k: v for k, v in DRAFT.items() if k != "course_id"}
    assert client.post("/api/ai/feedback", json=body, headers=AUTH).status_code == 422
    assert db.writes == []


@pytest.mark.parametrize(
    "body",
    [{}, {"score": 101}, {"score": -1}, {"score": None}, {"feedback_text": "   "}, {"status": "approved"}],
)
def test_invalid_edit(db, body):
    assert client.patch("/api/ai/feedback/1", json=body, headers=AUTH).status_code == 422
    assert db.writes == []


def test_approve_needs_score(db):
    db.rows[0]["score"] = None
    assert client.post("/api/ai/feedback/1/approve", headers=AUTH).status_code == 400
    assert db.writes == []


def test_approved_is_final(db):
    db.rows[0]["status"] = "approved"
    assert client.patch("/api/ai/feedback/1", json={"score": 1}, headers=AUTH).status_code == 409
    assert client.post("/api/ai/feedback/1/reject", headers=AUTH).status_code == 409
    assert db.writes == []


def test_duplicate_submission(db):
    db.write_status = 409
    assert client.post("/api/ai/feedback", json=DRAFT, headers=AUTH).status_code == 409


@pytest.mark.parametrize("status,saved", [(500, True), (200, False)])
def test_save_failure_is_never_reported_as_success(db, status, saved):
    db.write_status, db.saved = status, saved
    assert client.post("/api/ai/feedback/1/approve", headers=AUTH).status_code == 502


def test_database_not_configured(db, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "")
    assert client.get("/api/ai/feedback", headers=AUTH).status_code == 503


def test_feedback_bundle_lecturer_and_ai_with_attachments(db):
    db.submission_feedback_rows = [
        {
            "id": 10,
            "student_id": STUDENT_ID,
            "course_id": "course-a",
            "assignment_id": "a1",
            "submission_id": "s1",
            "source_type": "lecturer",
            "body": "Great structure",
        },
        {
            "id": 11,
            "student_id": STUDENT_ID,
            "course_id": "course-a",
            "assignment_id": "a1",
            "submission_id": "s1",
            "source_type": "ai",
            "body": "Add edge-case tests",
        },
    ]
    db.attachment_rows = [
        {"id": 1, "feedback_id": 10, "file_name": "rubric.pdf"},
        {"id": 2, "feedback_id": 11, "file_name": "notes.md"},
    ]

    r = client.get(f"/api/ai/feedback/assignments/a1/students/{STUDENT_ID}/bundle", headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["course_id"] == "course-a"
    assert len(body["lecturer_feedback"]) == 1
    assert len(body["ai_feedback"]) == 1
    assert body["lecturer_feedback"][0]["attachments"][0]["file_name"] == "rubric.pdf"
    assert body["ai_feedback"][0]["attachments"][0]["file_name"] == "notes.md"


def test_feedback_bundle_not_found_and_auth_required(db):
    r = client.get(f"/api/ai/feedback/assignments/a1/students/{STUDENT_ID}/bundle", headers=AUTH)
    assert r.status_code == 404

    unauth = client.get(f"/api/ai/feedback/assignments/a1/students/{STUDENT_ID}/bundle")
    assert unauth.status_code == 401

def test_bundle_omitted_submission_id_scopes_to_latest(monkeypatch):
    from app.services import feedback_service

    feedback_rows = [
        {
            "id": 101,
            "assignment_id": "a-1",
            "student_id": "s-1",
            "submission_id": "1",
            "course_id": "c-old",
            "source_type": "lecturer",
            "comment": "Attempt 1 comment",
            "created_at": "2026-12-01T10:00:00Z",
        },
        {
            "id": 201,
            "assignment_id": "a-1",
            "student_id": "s-1",
            "submission_id": "2",
            "course_id": "c-new",
            "source_type": "lecturer",
            "comment": "Attempt 2 lecturer comment",
            "created_at": "2026-12-05T10:00:00Z",
        },
        {
            "id": 202,
            "assignment_id": "a-1",
            "student_id": "s-1",
            "submission_id": "2",
            "course_id": "c-new",
            "source_type": "ai",
            "comment": "Attempt 2 AI comment",
            "created_at": "2026-12-05T10:05:00Z",
        },
    ]
    attachment_rows = [
        {"id": 1, "feedback_id": 101, "filename": "attempt1.pdf"},
        {"id": 2, "feedback_id": 201, "filename": "attempt2.pdf"},
    ]

    seen_tokens = []
    seen_feedback_ids = []

    def fake_list_submission_feedback(token, filters):
        seen_tokens.append(token)
        return feedback_rows

    def fake_list_feedback_attachments(token, feedback_ids):
        seen_tokens.append(token)
        seen_feedback_ids.append(feedback_ids)
        return [a for a in attachment_rows if a["feedback_id"] in feedback_ids]

    monkeypatch.setattr(
        feedback_service.repository,
        "list_submission_feedback",
        fake_list_submission_feedback,
    )
    monkeypatch.setattr(
        feedback_service.repository,
        "list_feedback_attachments",
        fake_list_feedback_attachments,
    )

    bundle = feedback_service.get_submission_feedback_bundle(
        token="user-jwt",
        assignment_id="a-1",
        student_id="s-1",
    )

    assert bundle["submission_id"] == "2"
    assert bundle["course_id"] == "c-new"
    assert [r["id"] for r in bundle["lecturer_feedback"]] == [201]
    assert [r["id"] for r in bundle["ai_feedback"]] == [202]
    assert [a["filename"] for a in bundle["lecturer_feedback"][0]["attachments"]] == ["attempt2.pdf"]
    assert seen_feedback_ids == [[201, 202]]
    assert seen_tokens == ["user-jwt", "user-jwt"]


def test_bundle_explicit_submission_id_scopes_to_requested(monkeypatch):
    from app.services import feedback_service

    feedback_rows = [
        {
            "id": 101,
            "assignment_id": "a-1",
            "student_id": "s-1",
            "submission_id": "1",
            "course_id": "c-old",
            "source_type": "lecturer",
            "comment": "Attempt 1 comment",
            "created_at": "2026-12-01T10:00:00Z",
        },
        {
            "id": 201,
            "assignment_id": "a-1",
            "student_id": "s-1",
            "submission_id": "2",
            "course_id": "c-new",
            "source_type": "lecturer",
            "comment": "Attempt 2 comment",
            "created_at": "2026-12-05T10:00:00Z",
        },
    ]
    attachment_rows = [
        {"id": 1, "feedback_id": 101, "filename": "attempt1.pdf"},
        {"id": 2, "feedback_id": 201, "filename": "attempt2.pdf"},
    ]

    monkeypatch.setattr(
        feedback_service.repository,
        "list_submission_feedback",
        lambda token, filters: feedback_rows,
    )
    monkeypatch.setattr(
        feedback_service.repository,
        "list_feedback_attachments",
        lambda token, feedback_ids: attachment_rows,
    )

    bundle = feedback_service.get_submission_feedback_bundle(
        token="user-jwt",
        assignment_id="a-1",
        student_id="s-1",
        submission_id="1",
    )

    assert bundle["submission_id"] == "1"
    assert bundle["course_id"] == "c-old"
    assert [r["id"] for r in bundle["lecturer_feedback"]] == [101]
    assert [a["filename"] for a in bundle["lecturer_feedback"][0]["attachments"]] == ["attempt1.pdf"]
    assert bundle["ai_feedback"] == []
from fastapi.testclient import TestClient
from app.data import notifications_repo
from app.data.supabase_client import SupabaseNotConfigured
from app.main import app

client = TestClient(app)

STUDENT_ID = "11111111-1111-1111-1111-111111111111"


def _sample_notification(**overrides):
    base = {
        "id": 1,
        "user_id": STUDENT_ID,
        "notification_type": "grades",
        "title": "New grade published: HW 1",
        "message": "Your grade for HW 1 in Software Engineering is 95.",
        "link_url": "/courses/cs101/assignments/hw1/grades",
        "course_id": "cs101",
        "assignment_id": "hw1",
        "grade": "95",
        "is_read": False,
        "read_at": None,
        "created_at": "2026-12-01T12:00:00+00:00",
    }
    base.update(overrides)
    return base


def test_create_grade_notification_when_preferences_enabled(monkeypatch):
    inserted_rows = []

    monkeypatch.setattr(
        notifications_repo,
        "get_user_preference",
        lambda user_id, ntype: {
            "user_id": user_id,
            "notification_type": ntype,
            "in_app_enabled": True,
            "frequency": "immediate",
        },
    )

    def fake_insert(row):
        inserted_rows.append(row)
        return _sample_notification(**row)

    monkeypatch.setattr(notifications_repo, "insert_notification", fake_insert)

    r = client.post(
        "/api/analytics/notifications/grades",
        json={
            "user_id": STUDENT_ID,
            "course_id": "cs101",
            "assignment_id": "hw1",
            "course_name": "Software Engineering",
            "assignment_title": "HW 1",
            "grade": 95,
        },
    )

    assert r.status_code == 201
    body = r.json()
    assert body["created"] is True
    assert body["skipped"] is False
    assert body["notification"]["title"] == "New grade published: HW 1"
    assert body["notification"]["link_url"] == "/courses/cs101/assignments/hw1/grades"
    assert body["notification"]["grade"] == "95"
    assert len(inserted_rows) == 1


def test_create_grade_notification_defaults_enabled_when_no_preference_row(monkeypatch):
    monkeypatch.setattr(notifications_repo, "get_user_preference", lambda *_: None)
    monkeypatch.setattr(
        notifications_repo,
        "insert_notification",
        lambda row: _sample_notification(**row),
    )

    r = client.post(
        "/api/analytics/notifications/grades",
        json={
            "user_id": STUDENT_ID,
            "course_id": "cs101",
            "assignment_id": "hw2",
            "grade": "88.5",
            "title": "Custom Title",
            "message": "Custom grade message",
            "link_url": "/custom/grades/link",
        },
    )

    assert r.status_code == 201
    body = r.json()
    assert body["created"] is True
    assert body["notification"]["title"] == "Custom Title"
    assert body["notification"]["message"] == "Custom grade message"
    assert body["notification"]["link_url"] == "/custom/grades/link"


def test_skip_grade_notification_when_in_app_disabled(monkeypatch):
    called = False

    monkeypatch.setattr(
        notifications_repo,
        "get_user_preference",
        lambda *_: {"in_app_enabled": False, "frequency": "immediate"},
    )

    def fail_if_called(_row):
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr(notifications_repo, "insert_notification", fail_if_called)

    r = client.post(
        "/api/analytics/notifications/grades",
        json={"user_id": STUDENT_ID, "grade": 90},
    )

    assert r.status_code == 200
    body = r.json()
    assert body["created"] is False
    assert body["skipped"] is True
    assert body["notification"] is None
    assert called is False


def test_skip_grade_notification_when_frequency_none(monkeypatch):
    called = False

    monkeypatch.setattr(
        notifications_repo,
        "get_user_preference",
        lambda *_: {"in_app_enabled": True, "frequency": "none"},
    )

    def fail_if_called(_row):
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr(notifications_repo, "insert_notification", fail_if_called)

    r = client.post(
        "/api/analytics/notifications/grades",
        json={"user_id": STUDENT_ID, "grade": 75},
    )

    assert r.status_code == 200
    body = r.json()
    assert body["created"] is False
    assert body["skipped"] is True
    assert called is False


def test_create_grade_notification_invalid_uuid_returns_422():
    r = client.post(
        "/api/analytics/notifications/grades",
        json={"user_id": "not-a-valid-uuid", "grade": 100},
    )
    assert r.status_code == 422


def test_notifications_missing_supabase_config_returns_503(monkeypatch):
    def raise_missing(*_args, **_kwargs):
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")

    monkeypatch.setattr(notifications_repo, "list_notifications", raise_missing)

    r = client.get(f"/api/analytics/notifications?user_id={STUDENT_ID}")
    assert r.status_code == 503


def test_list_notifications_with_unread_filter(monkeypatch):
    captured = {}

    def fake_list(user_id, unread_only=False, limit=50):
        captured["user_id"] = user_id
        captured["unread_only"] = unread_only
        captured["limit"] = limit
        return [_sample_notification(is_read=False)]

    monkeypatch.setattr(notifications_repo, "list_notifications", fake_list)

    r = client.get(
        f"/api/analytics/notifications?user_id={STUDENT_ID}&unread_only=true&limit=10"
    )

    assert r.status_code == 200
    assert captured == {"user_id": STUDENT_ID, "unread_only": True, "limit": 10}
    data = r.json()
    assert len(data) == 1
    assert data[0]["is_read"] is False


def test_mark_notification_read_success(monkeypatch):
    def fake_mark(notification_id, read_at, user_id=None):
        return _sample_notification(id=notification_id, is_read=True, read_at=read_at)

    monkeypatch.setattr(notifications_repo, "mark_notification_read", fake_mark)

    r = client.patch(f"/api/analytics/notifications/42/read?user_id={STUDENT_ID}")

    assert r.status_code == 200
    data = r.json()
    assert data["id"] == 42
    assert data["is_read"] is True
    assert data["read_at"] is not None


def test_mark_notification_read_not_found_returns_404(monkeypatch):
    monkeypatch.setattr(notifications_repo, "mark_notification_read", lambda *_, **__: None)

    r = client.patch("/api/analytics/notifications/999/read")
    assert r.status_code == 404

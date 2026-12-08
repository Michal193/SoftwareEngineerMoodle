import pytest
from fastapi.testclient import TestClient
from app.data import notifications_repo, supabase_client
from app.data.supabase_client import SupabaseNotConfigured
from app.main import app

client = TestClient(app)

STUDENT_ID = "11111111-1111-1111-1111-111111111111"
OTHER_STUDENT_ID = "22222222-2222-2222-2222-222222222222"
LECTURER_ID = "33333333-3333-3333-3333-333333333333"

STUDENT_HEADERS = {"Authorization": "Bearer student-token"}
LECTURER_HEADERS = {"Authorization": "Bearer lecturer-token"}
INTERNAL_SECRET = "test-internal-secret"
INTERNAL_HEADERS = {"X-Internal-Service-Key": INTERNAL_SECRET}


def _mock_internal_key(monkeypatch, secret: str = INTERNAL_SECRET):
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", secret)


def _mock_auth(monkeypatch):
    def fake_get_user(token: str):
        if token == "student-token":
            return {"id": STUDENT_ID, "role": "authenticated", "app_metadata": {"role": "student"}}
        if token == "other-student-token":
            return {"id": OTHER_STUDENT_ID, "role": "authenticated", "app_metadata": {"role": "student"}}
        if token == "lecturer-token":
            return {"id": LECTURER_ID, "role": "authenticated", "app_metadata": {"role": "lecturer"}}
        return None

    monkeypatch.setattr(supabase_client, "get_authenticated_user", fake_get_user)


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
    _mock_internal_key(monkeypatch)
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
        headers=INTERNAL_HEADERS,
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


def test_create_grade_notification_via_internal_service_key(monkeypatch):
    _mock_internal_key(monkeypatch)
    monkeypatch.setattr(notifications_repo, "get_user_preference", lambda *_: None)
    monkeypatch.setattr(
        notifications_repo,
        "insert_notification",
        lambda row: _sample_notification(**row),
    )

    r = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "grade": 100},
    )
    assert r.status_code == 201
    assert r.json()["created"] is True


def test_create_grade_notification_defaults_enabled_when_no_preference_row(monkeypatch):
    _mock_internal_key(monkeypatch)
    monkeypatch.setattr(notifications_repo, "get_user_preference", lambda *_: None)
    monkeypatch.setattr(
        notifications_repo,
        "insert_notification",
        lambda row: _sample_notification(**row),
    )

    r = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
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
    _mock_internal_key(monkeypatch)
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
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "grade": 90},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["created"] is False
    assert body["skipped"] is True
    assert body["notification"] is None
    assert called is False


def test_skip_grade_notification_when_frequency_none(monkeypatch):
    _mock_internal_key(monkeypatch)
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
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "grade": 75},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["created"] is False
    assert body["skipped"] is True
    assert called is False


def test_create_grade_notification_invalid_uuid_returns_422(monkeypatch):
    _mock_internal_key(monkeypatch)
    r = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json={"user_id": "not-a-valid-uuid", "grade": 100},
    )
    assert r.status_code == 422


def test_notifications_missing_supabase_config_returns_503(monkeypatch):
    def raise_missing(*_args, **_kwargs):
        raise SupabaseNotConfigured("SUPABASE_URL / SUPABASE_KEY are missing in .env")

    monkeypatch.setattr(supabase_client, "get_authenticated_user", raise_missing)

    r = client.get("/api/analytics/notifications", headers=STUDENT_HEADERS)
    assert r.status_code == 503


def test_list_notifications_uses_authenticated_user_and_unread_filter(monkeypatch):
    _mock_auth(monkeypatch)
    captured = {}

    def fake_list(user_id, unread_only=False, limit=50, access_token=None):
        captured["user_id"] = user_id
        captured["unread_only"] = unread_only
        captured["limit"] = limit
        captured["access_token"] = access_token
        return [_sample_notification(is_read=False)]

    monkeypatch.setattr(notifications_repo, "list_notifications", fake_list)

    r = client.get(
        "/api/analytics/notifications?unread_only=true&limit=10",
        headers=STUDENT_HEADERS,
    )
    assert r.status_code == 200
    assert captured == {
        "user_id": STUDENT_ID,
        "unread_only": True,
        "limit": 10,
        "access_token": "student-token",
    }
    data = r.json()
    assert len(data) == 1
    assert data[0]["is_read"] is False


def test_mark_notification_read_success(monkeypatch):
    _mock_auth(monkeypatch)
    captured = {}

    def fake_mark(notification_id, user_id, read_at, access_token=None):
        captured["notification_id"] = notification_id
        captured["user_id"] = user_id
        captured["access_token"] = access_token
        return _sample_notification(id=notification_id, user_id=user_id, is_read=True, read_at=read_at)

    monkeypatch.setattr(notifications_repo, "mark_notification_read", fake_mark)

    r = client.patch("/api/analytics/notifications/42/read", headers=STUDENT_HEADERS)
    assert r.status_code == 200
    assert captured == {
        "notification_id": 42,
        "user_id": STUDENT_ID,
        "access_token": "student-token",
    }
    data = r.json()
    assert data["id"] == 42
    assert data["is_read"] is True
    assert data["read_at"] is not None


def test_mark_notification_read_not_found_returns_404(monkeypatch):
    _mock_auth(monkeypatch)
    monkeypatch.setattr(notifications_repo, "mark_notification_read", lambda *_, **__: None)

    r = client.patch("/api/analytics/notifications/999/read", headers=STUDENT_HEADERS)
    assert r.status_code == 404


# --- Authorization tests ---


def test_unauthenticated_requests_return_401(monkeypatch):
    _mock_auth(monkeypatch)

    r_list = client.get("/api/analytics/notifications")
    assert r_list.status_code == 401

    r_patch = client.patch("/api/analytics/notifications/1/read")
    assert r_patch.status_code == 401

    r_create = client.post(
        "/api/analytics/notifications/grades",
        json={"user_id": STUDENT_ID, "grade": 95},
    )
    assert r_create.status_code == 401


def test_invalid_token_returns_401(monkeypatch):
    _mock_auth(monkeypatch)
    r = client.get(
        "/api/analytics/notifications",
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert r.status_code == 401


def test_student_cannot_list_another_users_notifications_returns_403(monkeypatch):
    _mock_auth(monkeypatch)
    r = client.get(
        f"/api/analytics/notifications?user_id={OTHER_STUDENT_ID}",
        headers=STUDENT_HEADERS,
    )
    assert r.status_code == 403


def test_student_cannot_mark_another_users_notification_read(monkeypatch):
    _mock_auth(monkeypatch)

    # 1. Explicit target of another user_id -> 403 Forbidden
    r_forbidden = client.patch(
        f"/api/analytics/notifications/42/read?user_id={OTHER_STUDENT_ID}",
        headers=STUDENT_HEADERS,
    )
    assert r_forbidden.status_code == 403

    # 2. Attempting to mark notification #42 owned by OTHER_STUDENT_ID without query param
    # enforces current_user_id in the repo query so OTHER_STUDENT_ID's row is never updated
    owned_by_other = {42: OTHER_STUDENT_ID}

    def fake_mark(notification_id, user_id, read_at, access_token=None):
        if owned_by_other.get(notification_id) != user_id:
            return None
        return _sample_notification(id=notification_id, user_id=user_id, is_read=True, read_at=read_at)

    monkeypatch.setattr(notifications_repo, "mark_notification_read", fake_mark)

    r_not_owner = client.patch("/api/analytics/notifications/42/read", headers=STUDENT_HEADERS)
    assert r_not_owner.status_code == 404


def test_invalid_internal_service_key_returns_403(monkeypatch):
    _mock_internal_key(monkeypatch)
    r = client.post(
        "/api/analytics/notifications/grades",
        headers={"X-Internal-Service-Key": "wrong-secret"},
        json={"user_id": STUDENT_ID, "grade": 100},
    )
    assert r.status_code == 403


@pytest.mark.parametrize(
    "configured_value,sent_value",
    [
        (None, ""),
        (None, "anything"),
        ("", ""),
        ("   ", "anything"),
        ("your_internal_service_key", "your_internal_service_key"),
        ("YOUR_KEY_HERE", "YOUR_KEY_HERE"),
    ],
)
def test_unconfigured_or_placeholder_internal_service_key_fails_closed_403(
    monkeypatch, configured_value, sent_value
):
    if configured_value is None:
        monkeypatch.delenv("INTERNAL_SERVICE_KEY", raising=False)
    else:
        monkeypatch.setenv("INTERNAL_SERVICE_KEY", configured_value)

    r = client.post(
        "/api/analytics/notifications/grades",
        headers={"X-Internal-Service-Key": sent_value},
        json={"user_id": STUDENT_ID, "grade": 100},
    )
    assert r.status_code == 403


def test_supabase_service_role_key_is_not_accepted_as_internal_service_key(monkeypatch):
    monkeypatch.delenv("INTERNAL_SERVICE_KEY", raising=False)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")

    r = client.post(
        "/api/analytics/notifications/grades",
        headers={"X-Internal-Service-Key": "service-role-secret"},
        json={"user_id": STUDENT_ID, "grade": 100},
    )
    assert r.status_code == 403


def test_direct_bearer_tokens_fail_closed_403_without_internal_service_key(monkeypatch):
    _mock_internal_key(monkeypatch)
    _mock_auth(monkeypatch)

    for headers in (
        STUDENT_HEADERS,
        LECTURER_HEADERS,
        {"Authorization": "Bearer any-spoofed-jwt"},
    ):
        r = client.post(
            "/api/analytics/notifications/grades",
            headers=headers,
            json={"user_id": STUDENT_ID, "grade": 100},
        )
        assert r.status_code == 403
        assert "X-Internal-Service-Key" in r.json()["detail"]


# --- Validation & Supabase client RLS/header tests ---


@pytest.mark.parametrize(
    "bad_link",
    [
        "https://evil-phishing.example.com/grades",
        "http://example.com/grades",
        "//evil.example.com/grades",
        "javascript:alert(1)",
        "courses/cs101/grades",
    ],
)
def test_create_grade_notification_rejects_non_relative_link_url(monkeypatch, bad_link):
    _mock_internal_key(monkeypatch)
    r = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "grade": 95, "link_url": bad_link},
    )
    assert r.status_code == 422


def test_supabase_client_update_sends_return_representation_header(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")

    captured = {}

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [{"id": 1, "is_read": True}]

    def fake_patch(url, json, headers, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return DummyResponse()

    monkeypatch.setattr(supabase_client.httpx, "patch", fake_patch)

    rows = supabase_client.update("notifications", "id=eq.1", {"is_read": True})
    assert rows == [{"id": 1, "is_read": True}]
    assert captured["headers"].get("Prefer") == "return=representation"
    assert captured["headers"].get("apikey") == "service-role-secret"


def test_list_notifications_forwards_caller_jwt_with_anon_key_for_rls(monkeypatch):
    _mock_auth(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-public-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")

    captured = {}

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [_sample_notification(is_read=False)]

    def fake_get(url, headers, timeout):
        captured["url"] = url
        captured["headers"] = headers
        return DummyResponse()

    monkeypatch.setattr(supabase_client.httpx, "get", fake_get)

    r = client.get("/api/analytics/notifications", headers=STUDENT_HEADERS)
    assert r.status_code == 200
    assert captured["headers"]["apikey"] == "anon-public-key"
    assert captured["headers"]["Authorization"] == "Bearer student-token"


def test_mark_notification_read_forwards_caller_jwt_and_only_updates_read_fields(monkeypatch):
    _mock_auth(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-public-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")

    captured = {}

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return [_sample_notification(id=42, is_read=True, read_at="2026-12-08T12:00:00+00:00")]

    def fake_patch(url, json, headers, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return DummyResponse()

    monkeypatch.setattr(supabase_client.httpx, "patch", fake_patch)

    # Even if a client sends extra mutable fields in the body, PATCH must only write is_read + read_at.
    r = client.patch(
        "/api/analytics/notifications/42/read",
        headers=STUDENT_HEADERS,
        json={
            "title": "Tampered Title",
            "message": "Tampered Message",
            "grade": "100",
            "user_id": OTHER_STUDENT_ID,
        },
    )
    assert r.status_code == 200
    assert set(captured["json"].keys()) == {"is_read", "read_at"}
    assert captured["json"]["is_read"] is True
    assert captured["headers"]["apikey"] == "anon-public-key"
    assert captured["headers"]["Authorization"] == "Bearer student-token"
    assert captured["headers"]["Prefer"] == "return=representation"


@pytest.mark.parametrize("frequency", ["daily", "weekly"])
def test_daily_and_weekly_preferences_still_create_immediate_in_app_notifications(
    monkeypatch, frequency
):
    _mock_internal_key(monkeypatch)
    monkeypatch.setattr(
        notifications_repo,
        "get_user_preference",
        lambda user_id, ntype: {
            "user_id": user_id,
            "notification_type": ntype,
            "in_app_enabled": True,
            "frequency": frequency,
        },
    )
    monkeypatch.setattr(
        notifications_repo,
        "insert_notification",
        lambda row: _sample_notification(**row),
    )

    r = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "grade": 92},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["created"] is True
    assert body["skipped"] is False
"""Tests for personal notification preferences API (US #90 / Task #124)."""
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.data.supabase_client import SupabaseNotConfigured
from app.main import app

client = TestClient(app)

STUDENT_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"
LECTURER_ID = "33333333-3333-3333-3333-333333333333"

STUDENT_HEADERS = {"Authorization": "Bearer student-jwt"}
LECTURER_HEADERS = {"Authorization": "Bearer lecturer-jwt"}
INTERNAL_SECRET = "test-internal-secret"
INTERNAL_HEADERS = {"X-Internal-Service-Key": INTERNAL_SECRET}

EXPECTED_CANONICAL_TYPES = [
    "grades",
    "assignment_reminders",
    "course_updates",
    "submissions",
    "system_alerts",
]


def _mock_auth_and_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-public-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", INTERNAL_SECRET)

    def fake_get_user(token: str):
        if token == "student-jwt":
            return {"id": STUDENT_ID, "role": "authenticated"}
        if token == "other-jwt":
            return {"id": OTHER_USER_ID, "role": "authenticated"}
        if token == "lecturer-jwt":
            return {"id": LECTURER_ID, "role": "authenticated"}
        return None

    monkeypatch.setattr(supabase_client, "get_authenticated_user", fake_get_user)


class FakeSupabasePreferencesStore:
    """In-memory PostgREST fake for public.notification_preferences & notifications."""

    def __init__(self, initial_rows: list[dict] | None = None):
        self.rows: dict[tuple[str, str], dict] = {}
        self.get_calls: list[dict] = []
        self.post_calls: list[dict] = []
        self.notifications: list[dict] = []
        for row in initial_rows or []:
            self.rows[(row["user_id"], row["notification_type"])] = dict(row)

    def install(self, monkeypatch):
        def fake_get(url, headers, timeout):
            self.get_calls.append({"url": url, "headers": dict(headers), "timeout": timeout})
            parsed = urlsplit(url)
            table = parsed.path.rsplit("/", 1)[-1]
            params = parse_qs(parsed.query)
            if table == "notification_preferences":
                user_filter = params.get("user_id", [""])[0].removeprefix("eq.")
                type_filter = params.get("notification_type", [""])[0].removeprefix("eq.")
                matched = [
                    dict(row)
                    for (uid, ntype), row in self.rows.items()
                    if (not user_filter or uid == user_filter)
                    and (not type_filter or ntype == type_filter)
                ]
                return httpx.Response(200, json=matched, request=httpx.Request("GET", url))
            raise AssertionError(f"Unexpected GET to {url}")

        def fake_post(url, json, headers, timeout):
            self.post_calls.append(
                {"url": url, "json": json, "headers": dict(headers), "timeout": timeout}
            )
            parsed = urlsplit(url)
            table = parsed.path.rsplit("/", 1)[-1]
            if table == "notification_preferences":
                items = json if isinstance(json, list) else [json]
                saved = []
                for item in items:
                    stored = {
                        "user_id": item["user_id"],
                        "notification_type": item["notification_type"],
                        "email_enabled": item["email_enabled"],
                        "in_app_enabled": item["in_app_enabled"],
                        "frequency": item["frequency"],
                        "updated_at": "2026-12-29T10:00:00+00:00",
                    }
                    self.rows[(stored["user_id"], stored["notification_type"])] = stored
                    saved.append(dict(stored))
                return httpx.Response(200, json=saved, request=httpx.Request("POST", url))
            if table == "notifications":
                notif = {
                    "id": len(self.notifications) + 1,
                    "is_read": False,
                    "read_at": None,
                    "created_at": "2026-12-29T10:05:00+00:00",
                    **json,
                }
                self.notifications.append(notif)
                return httpx.Response(201, json=[notif], request=httpx.Request("POST", url))
            raise AssertionError(f"Unexpected POST to {url}")

        monkeypatch.setattr(supabase_client.httpx, "get", fake_get)
        monkeypatch.setattr(supabase_client.httpx, "post", fake_post)
        return self


# --- Success cases ---


def test_get_preferences_returns_all_canonical_defaults_for_new_user(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    store = FakeSupabasePreferencesStore().install(monkeypatch)

    r = client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS)
    assert r.status_code == 200
    body = r.json()
    assert body["user_id"] == STUDENT_ID
    assert [p["notification_type"] for p in body["preferences"]] == EXPECTED_CANONICAL_TYPES
    for pref in body["preferences"]:
        assert pref["email_enabled"] is True
        assert pref["in_app_enabled"] is True
        assert pref["frequency"] == "immediate"
        assert pref["updated_at"] is None
    # GET must not mutate DB state
    assert store.post_calls == []


def test_get_preferences_works_for_lecturer_role_and_merges_partial_rows_with_defaults(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    FakeSupabasePreferencesStore(
        initial_rows=[
            {
                "user_id": LECTURER_ID,
                "notification_type": "submissions",
                "email_enabled": False,
                "in_app_enabled": True,
                "frequency": "daily",
                "updated_at": "2026-12-20T09:30:00+00:00",
            },
            {
                "user_id": LECTURER_ID,
                "notification_type": "system_alerts",
                "email_enabled": True,
                "in_app_enabled": False,
                "frequency": "weekly",
                "updated_at": "2026-12-21T11:00:00+00:00",
            },
        ]
    ).install(monkeypatch)

    r = client.get(
        f"/api/analytics/notification-preferences?user_id={LECTURER_ID}",
        headers=LECTURER_HEADERS,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["user_id"] == LECTURER_ID
    by_type = {p["notification_type"]: p for p in body["preferences"]}
    assert list(by_type.keys()) == EXPECTED_CANONICAL_TYPES

    assert by_type["submissions"] == {
        "notification_type": "submissions",
        "email_enabled": False,
        "in_app_enabled": True,
        "frequency": "daily",
        "updated_at": "2026-12-20T09:30:00+00:00",
    }
    assert by_type["system_alerts"]["in_app_enabled"] is False
    assert by_type["system_alerts"]["frequency"] == "weekly"
    # Unsaved types synthesize defaults cleanly
    assert by_type["grades"] == {
        "notification_type": "grades",
        "email_enabled": True,
        "in_app_enabled": True,
        "frequency": "immediate",
        "updated_at": None,
    }


def test_put_preferences_single_and_batch_upsert_preserves_untouched_types(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    store = FakeSupabasePreferencesStore(
        initial_rows=[
            {
                "user_id": STUDENT_ID,
                "notification_type": "course_updates",
                "email_enabled": False,
                "in_app_enabled": False,
                "frequency": "none",
                "updated_at": "2026-12-28T08:00:00+00:00",
            }
        ]
    ).install(monkeypatch)

    # 1. Partial PUT updating only 'grades' preserves existing 'course_updates'
    r1 = client.put(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": False,
                    "in_app_enabled": True,
                    "frequency": "daily",
                }
            ]
        },
    )
    assert r1.status_code == 200
    by_type_1 = {p["notification_type"]: p for p in r1.json()["preferences"]}
    assert by_type_1["grades"]["email_enabled"] is False
    assert by_type_1["grades"]["in_app_enabled"] is True
    assert by_type_1["grades"]["frequency"] == "daily"
    assert by_type_1["grades"]["updated_at"] is not None
    assert by_type_1["course_updates"]["frequency"] == "none"
    assert by_type_1["assignment_reminders"]["frequency"] == "immediate"

    # 2. Full batch PUT updating all 5 types idempotently
    all_five = [
        {
            "notification_type": ntype,
            "email_enabled": ntype != "course_updates",
            "in_app_enabled": True,
            "frequency": "weekly" if ntype == "assignment_reminders" else "immediate",
        }
        for ntype in EXPECTED_CANONICAL_TYPES
    ]
    r2 = client.put(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json={"preferences": all_five},
    )
    assert r2.status_code == 200
    by_type_2 = {p["notification_type"]: p for p in r2.json()["preferences"]}
    assert by_type_2["assignment_reminders"]["frequency"] == "weekly"
    assert by_type_2["course_updates"]["email_enabled"] is False
    assert by_type_2["grades"]["email_enabled"] is True

    # Verify PostgREST upsert contract (on_conflict + merge-duplicates)
    last_post = store.post_calls[-1]
    assert "on_conflict=user_id,notification_type" in last_post["url"]
    assert last_post["headers"]["Prefer"] == "resolution=merge-duplicates,return=representation"
    assert all(row["user_id"] == STUDENT_ID for row in last_post["json"])


def test_patch_preferences_updates_only_supplied_fields_without_wiping_others(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    FakeSupabasePreferencesStore(
        initial_rows=[
            {
                "user_id": STUDENT_ID,
                "notification_type": "grades",
                "email_enabled": True,
                "in_app_enabled": False,
                "frequency": "daily",
                "updated_at": "2026-12-28T08:00:00+00:00",
            }
        ]
    ).install(monkeypatch)

    r = client.patch(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json={
            "preferences": [
                {"notification_type": "grades", "email_enabled": False},
                {"notification_type": "assignment_reminders", "frequency": "weekly"},
            ]
        },
    )
    assert r.status_code == 200
    by_type = {p["notification_type"]: p for p in r.json()["preferences"]}
    # 'grades' kept in_app_enabled=False and frequency='daily' while toggling email_enabled
    assert by_type["grades"]["email_enabled"] is False
    assert by_type["grades"]["in_app_enabled"] is False
    assert by_type["grades"]["frequency"] == "daily"
    # 'assignment_reminders' kept default channels while updating frequency
    assert by_type["assignment_reminders"]["email_enabled"] is True
    assert by_type["assignment_reminders"]["in_app_enabled"] is True
    assert by_type["assignment_reminders"]["frequency"] == "weekly"


def test_persisted_preferences_are_reflected_on_reread_and_respected_before_sending_notifications(
    monkeypatch,
):
    """AC #2: Persisted preferences are retrieved via GET and respected before sending notifications."""
    _mock_auth_and_env(monkeypatch)
    FakeSupabasePreferencesStore().install(monkeypatch)

    # 1. Disable in-app grade notifications via PUT
    put_res = client.put(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": False,
                    "frequency": "immediate",
                }
            ]
        },
    )
    assert put_res.status_code == 200

    # 2. Re-read via GET confirms persistence
    get_res = client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS)
    assert get_res.status_code == 200
    grades_pref = next(
        p for p in get_res.json()["preferences"] if p["notification_type"] == "grades"
    )
    assert grades_pref["in_app_enabled"] is False

    # 3. Grade notification flow reads persisted preference and skips delivery
    skipped_res = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "course_id": "cs101", "assignment_id": "hw1", "grade": 98},
    )
    assert skipped_res.status_code == 200
    assert skipped_res.json()["created"] is False
    assert skipped_res.json()["skipped"] is True

    # 4. Re-enable in-app grade notifications via PATCH -> notification now created
    patch_res = client.patch(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json={"preferences": [{"notification_type": "grades", "in_app_enabled": True}]},
    )
    assert patch_res.status_code == 200

    created_res = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json={"user_id": STUDENT_ID, "course_id": "cs101", "assignment_id": "hw1", "grade": 98},
    )
    assert created_res.status_code == 201
    assert created_res.json()["created"] is True


# --- Validation & edge cases (422) ---


@pytest.mark.parametrize(
    "payload",
    [
        # Empty list
        {"preferences": []},
        # Unknown notification_type
        {
            "preferences": [
                {
                    "notification_type": "marketing_spam",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ]
        },
        # Unknown frequency
        {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "hourly",
                }
            ]
        },
        # Non-boolean channel flags (StrictBool rejects string/int/null)
        {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": "true",
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ]
        },
        {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": 1,
                    "frequency": "immediate",
                }
            ]
        },
        {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": None,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ]
        },
        # Extra/forbidden field on root body (user_id injection attempt)
        {
            "user_id": OTHER_USER_ID,
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ],
        },
        # Extra/forbidden field on item (id / user_id / created_at injection)
        {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                    "user_id": OTHER_USER_ID,
                }
            ]
        },
        # Duplicate notification_type in same request
        {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                },
                {
                    "notification_type": "grades",
                    "email_enabled": False,
                    "in_app_enabled": False,
                    "frequency": "none",
                },
            ]
        },
    ],
)
def test_put_preferences_rejects_invalid_payloads_with_422(monkeypatch, payload):
    _mock_auth_and_env(monkeypatch)
    store = FakeSupabasePreferencesStore().install(monkeypatch)

    r = client.put(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json=payload,
    )
    assert r.status_code == 422
    assert store.post_calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {"preferences": []},
        {"preferences": [{"notification_type": "grades"}]},
        {"preferences": [{"notification_type": "grades", "email_enabled": "false"}]},
        {"preferences": [{"notification_type": "grades", "frequency": "yearly"}]},
        {
            "preferences": [
                {"notification_type": "grades", "email_enabled": False},
                {"notification_type": "grades", "in_app_enabled": False},
            ]
        },
        {
            "preferences": [
                {"notification_type": "grades", "email_enabled": False, "user_id": OTHER_USER_ID}
            ]
        },
    ],
)
def test_patch_preferences_rejects_invalid_payloads_with_422(monkeypatch, payload):
    _mock_auth_and_env(monkeypatch)
    store = FakeSupabasePreferencesStore().install(monkeypatch)

    r = client.patch(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json=payload,
    )
    assert r.status_code == 422
    assert store.post_calls == []


# --- Security & authorization (401 / 403 / RLS JWT forwarding) ---


def test_unauthenticated_and_invalid_tokens_return_401(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    valid_put = {
        "preferences": [
            {
                "notification_type": "grades",
                "email_enabled": True,
                "in_app_enabled": True,
                "frequency": "immediate",
            }
        ]
    }
    valid_patch = {"preferences": [{"notification_type": "grades", "email_enabled": False}]}

    # Missing header
    assert client.get("/api/analytics/notification-preferences").status_code == 401
    assert client.put("/api/analytics/notification-preferences", json=valid_put).status_code == 401
    assert client.patch("/api/analytics/notification-preferences", json=valid_patch).status_code == 401

    # Malformed & invalid tokens
    for bad_headers in (
        {"Authorization": "Basic abc123"},
        {"Authorization": "Bearer   "},
        {"Authorization": "Bearer expired-or-invalid-jwt"},
    ):
        assert (
            client.get("/api/analytics/notification-preferences", headers=bad_headers).status_code
            == 401
        )
        assert (
            client.put(
                "/api/analytics/notification-preferences",
                headers=bad_headers,
                json=valid_put,
            ).status_code
            == 401
        )
        assert (
            client.patch(
                "/api/analytics/notification-preferences",
                headers=bad_headers,
                json=valid_patch,
            ).status_code
            == 401
        )


def test_cross_user_access_attempt_via_user_id_query_returns_403(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    store = FakeSupabasePreferencesStore().install(monkeypatch)

    r_get = client.get(
        f"/api/analytics/notification-preferences?user_id={OTHER_USER_ID}",
        headers=STUDENT_HEADERS,
    )
    assert r_get.status_code == 403

    r_put = client.put(
        f"/api/analytics/notification-preferences?user_id={OTHER_USER_ID}",
        headers=STUDENT_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": False,
                    "in_app_enabled": False,
                    "frequency": "none",
                }
            ]
        },
    )
    assert r_put.status_code == 403

    r_patch = client.patch(
        f"/api/analytics/notification-preferences?user_id={OTHER_USER_ID}",
        headers=STUDENT_HEADERS,
        json={"preferences": [{"notification_type": "grades", "email_enabled": False}]},
    )
    assert r_patch.status_code == 403

    # Must fail before touching Supabase
    assert store.get_calls == []
    assert store.post_calls == []


def test_repository_forwards_caller_jwt_with_anon_key_never_service_role(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    store = FakeSupabasePreferencesStore().install(monkeypatch)

    assert (
        client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS).status_code
        == 200
    )
    assert (
        client.put(
            "/api/analytics/notification-preferences",
            headers=STUDENT_HEADERS,
            json={
                "preferences": [
                    {
                        "notification_type": "grades",
                        "email_enabled": False,
                        "in_app_enabled": True,
                        "frequency": "daily",
                    }
                ]
            },
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/analytics/notification-preferences",
            headers=STUDENT_HEADERS,
            json={"preferences": [{"notification_type": "grades", "frequency": "weekly"}]},
        ).status_code
        == 200
    )

    assert len(store.get_calls) >= 2
    assert len(store.post_calls) == 2
    for call in [*store.get_calls, *store.post_calls]:
        assert call["headers"]["apikey"] == "anon-public-key"
        assert call["headers"]["Authorization"] == "Bearer student-jwt"
        assert "service-role-secret" not in str(call["headers"])


# --- Upstream error handling ---


def test_supabase_not_configured_returns_503(monkeypatch):
    _mock_auth_and_env(monkeypatch)
    monkeypatch.setattr(
        supabase_client,
        "select",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            SupabaseNotConfigured("SUPABASE_URL missing")
        ),
    )

    r = client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS)
    assert r.status_code == 503


def test_supabase_network_and_status_errors_map_cleanly_without_leaking_details(monkeypatch):
    _mock_auth_and_env(monkeypatch)

    # Network error -> 502
    def raise_connect_error(*_args, **_kwargs):
        raise httpx.ConnectError("connection refused to internal-host")

    monkeypatch.setattr(supabase_client.httpx, "get", raise_connect_error)
    r_net = client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS)
    assert r_net.status_code == 502
    assert "internal-host" not in r_net.text

    # Upstream 500 -> 502 without leaking upstream response body
    def raise_500(*_args, **_kwargs):
        req = httpx.Request("GET", "https://example.supabase.co/rest/v1/notification_preferences")
        res = httpx.Response(500, text="secret internal postgres trace", request=req)
        raise httpx.HTTPStatusError("upstream failure", request=req, response=res)

    monkeypatch.setattr(supabase_client.httpx, "get", raise_500)
    r_500 = client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS)
    assert r_500.status_code == 502
    assert "secret internal postgres trace" not in r_500.text

    # Upstream 401 -> 401
    def raise_401(*_args, **_kwargs):
        req = httpx.Request("GET", "https://example.supabase.co/rest/v1/notification_preferences")
        res = httpx.Response(401, text="JWT expired", request=req)
        raise httpx.HTTPStatusError("unauthorized", request=req, response=res)

    monkeypatch.setattr(supabase_client.httpx, "get", raise_401)
    assert (
        client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS).status_code
        == 401
    )

    # Upstream 403 (RLS policy denial) -> 403
    def raise_403(*_args, **_kwargs):
        req = httpx.Request("POST", "https://example.supabase.co/rest/v1/notification_preferences")
        res = httpx.Response(403, text="new row violates row-level security policy", request=req)
        raise httpx.HTTPStatusError("forbidden", request=req, response=res)

    monkeypatch.setattr(supabase_client.httpx, "post", raise_403)
    r_403 = client.put(
        "/api/analytics/notification-preferences",
        headers=STUDENT_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ]
        },
    )
    assert r_403.status_code == 403

    # Unexpected internal error -> 500 with generic message
    def raise_boom(*_args, **_kwargs):
        raise RuntimeError("unexpected boom details")

    monkeypatch.setattr(supabase_client.httpx, "get", raise_boom)
    r_boom = client.get("/api/analytics/notification-preferences", headers=STUDENT_HEADERS)
    assert r_boom.status_code == 500
    assert r_boom.json() == {"detail": "Internal server error"}
    assert "unexpected boom details" not in r_boom.text

"""Unit tests for notification preferences data/repository, upsert client, and service layers (US #90 / Task #128)."""
import httpx
import pytest

from app.data import notification_preferences_repo as repo
from app.data import supabase_client
from app.models.notification_preference import (
    CANONICAL_NOTIFICATION_TYPES,
    NotificationFrequency,
    NotificationPreferenceItem,
    NotificationPreferencePatchItem,
    NotificationType,
)
from app.services import notification_preferences_service as service

USER_ID = "11111111-1111-1111-1111-111111111111"
OTHER_USER_ID = "22222222-2222-2222-2222-222222222222"


# ====================================================================
# A. Repository & Data-Layer Unit Tests
# ====================================================================


@pytest.mark.parametrize(
    "bad_user_id,bad_token",
    [
        ("", "valid-jwt"),
        ("   ", "valid-jwt"),
        (None, "valid-jwt"),
        (12345, "valid-jwt"),
        (USER_ID, ""),
        (USER_ID, "   "),
        (USER_ID, None),
        (USER_ID, ["not-a-str"]),
    ],
)
def test_repo_guards_reject_missing_or_invalid_user_context_before_http(
    monkeypatch, bad_user_id, bad_token
):
    select_called = False
    upsert_called = False

    def fail_select(*_args, **_kwargs):
        nonlocal select_called
        select_called = True
        raise AssertionError("db.select must not be called")

    def fail_upsert(*_args, **_kwargs):
        nonlocal upsert_called
        upsert_called = True
        raise AssertionError("db.upsert must not be called")

    monkeypatch.setattr(repo.db, "select", fail_select)
    monkeypatch.setattr(repo.db, "upsert", fail_upsert)

    with pytest.raises(ValueError):
        repo.list_user_preferences(bad_user_id, access_token=bad_token)

    with pytest.raises(ValueError):
        repo.upsert_user_preferences(
            bad_user_id,
            [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ],
            access_token=bad_token,
        )

    assert select_called is False
    assert upsert_called is False


def test_list_user_preferences_builds_exact_encoded_query_and_forwards_token(monkeypatch):
    captured = {}

    def fake_select(table, query, access_token=None):
        captured["table"] = table
        captured["query"] = query
        captured["access_token"] = access_token
        return [
            {
                "notification_type": "grades",
                "email_enabled": True,
                "in_app_enabled": False,
                "frequency": "daily",
                "updated_at": "2026-12-29T08:00:00+00:00",
            }
        ]

    monkeypatch.setattr(repo.db, "select", fake_select)

    rows = repo.list_user_preferences("  user/with&special=chars  ", access_token="  caller-jwt  ")
    assert len(rows) == 1
    assert captured["table"] == "notification_preferences"
    assert captured["query"] == (
        "select=notification_type,email_enabled,in_app_enabled,frequency,updated_at"
        "&user_id=eq.user%2Fwith%26special%3Dchars"
    )
    assert captured["access_token"] == "caller-jwt"


@pytest.mark.parametrize(
    "malformed_payload",
    [
        None,
        {"error": "unexpected object"},
        "not-a-list",
        ["not-a-dict"],
        [{"notification_type": "grades"}, 42],
    ],
)
def test_list_and_upsert_reject_malformed_supabase_responses(monkeypatch, malformed_payload):
    monkeypatch.setattr(repo.db, "select", lambda *_, **__: malformed_payload)
    monkeypatch.setattr(repo.db, "upsert", lambda *_, **__: malformed_payload)

    with pytest.raises(ValueError, match="invalid response"):
        repo.list_user_preferences(USER_ID, access_token="caller-jwt")

    with pytest.raises(ValueError, match="invalid response"):
        repo.upsert_user_preferences(
            USER_ID,
            [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                }
            ],
            access_token="caller-jwt",
        )


def test_upsert_user_preferences_empty_list_short_circuits_without_db_call(monkeypatch):
    called = False

    def fail_upsert(*_args, **_kwargs):
        nonlocal called
        called = True
        return []

    monkeypatch.setattr(repo.db, "upsert", fail_upsert)
    assert repo.upsert_user_preferences(USER_ID, [], access_token="caller-jwt") == []
    assert called is False


def test_upsert_user_preferences_binds_verified_user_id_and_whitelists_columns(monkeypatch):
    captured = {}

    def fake_upsert(table, rows, *, on_conflict, access_token=None):
        captured["table"] = table
        captured["rows"] = rows
        captured["on_conflict"] = on_conflict
        captured["access_token"] = access_token
        return rows

    monkeypatch.setattr(repo.db, "upsert", fake_upsert)

    dirty_input = [
        {
            "id": 999,
            "user_id": OTHER_USER_ID,
            "notification_type": "grades",
            "email_enabled": False,
            "in_app_enabled": True,
            "frequency": "daily",
            "created_at": "1999-01-01T00:00:00Z",
            "updated_at": "1999-01-01T00:00:00Z",
            "role": "admin",
        }
    ]

    result = repo.upsert_user_preferences(
        f" {USER_ID} ",
        dirty_input,
        access_token=" caller-jwt ",
    )

    assert captured["table"] == "notification_preferences"
    assert captured["on_conflict"] == "user_id,notification_type"
    assert captured["access_token"] == "caller-jwt"
    assert captured["rows"] == [
        {
            "user_id": USER_ID,
            "notification_type": "grades",
            "email_enabled": False,
            "in_app_enabled": True,
            "frequency": "daily",
        }
    ]
    assert result == captured["rows"]


def test_supabase_client_upsert_short_circuits_empty_list_and_sends_rls_or_service_headers(
    monkeypatch,
):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-public-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")

    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append({"url": url, "json": json, "headers": dict(headers), "timeout": timeout})
        return httpx.Response(200, json=[{"ok": True}], request=httpx.Request("POST", url))

    monkeypatch.setattr(supabase_client.httpx, "post", fake_post)

    # 1. Empty list short-circuits with zero HTTP calls
    assert (
        supabase_client.upsert(
            "notification_preferences",
            [],
            on_conflict="user_id,notification_type",
            access_token="caller-jwt",
        )
        == []
    )
    assert calls == []

    # 2. Caller access_token uses anon key + Bearer JWT (RLS enforced)
    row = {"user_id": USER_ID, "notification_type": "grades"}
    res_access = supabase_client.upsert(
        "notification_preferences",
        [row],
        on_conflict="user_id,notification_type",
        access_token="caller-jwt",
    )
    assert res_access == [{"ok": True}]
    assert calls[0]["url"] == (
        "https://example.supabase.co/rest/v1/notification_preferences"
        "?on_conflict=user_id,notification_type"
    )
    assert calls[0]["headers"]["Prefer"] == "resolution=merge-duplicates,return=representation"
    assert calls[0]["headers"]["apikey"] == "anon-public-key"
    assert calls[0]["headers"]["Authorization"] == "Bearer caller-jwt"

    # 3. Caller user_token alias also uses anon key + Bearer JWT
    supabase_client.upsert(
        "notification_preferences",
        row,
        on_conflict="user_id,notification_type",
        user_token="alias-jwt",
    )
    assert calls[1]["headers"]["apikey"] == "anon-public-key"
    assert calls[1]["headers"]["Authorization"] == "Bearer alias-jwt"

    # 4. No user token falls back to _service_config()
    supabase_client.upsert(
        "notification_preferences",
        [row],
        on_conflict="user_id,notification_type",
    )
    assert calls[2]["headers"]["apikey"] == "service-role-secret"
    assert calls[2]["headers"]["Authorization"] == "Bearer service-role-secret"


# ====================================================================
# B. Service-Layer Unit Tests & Edge Cases
# ====================================================================


def test_service_get_for_brand_new_user_returns_canonical_defaults_without_writes(monkeypatch):
    upsert_called = False
    monkeypatch.setattr(repo, "list_user_preferences", lambda *_, **__: [])

    def fail_upsert(*_args, **_kwargs):
        nonlocal upsert_called
        upsert_called = True
        return []

    monkeypatch.setattr(repo, "upsert_user_preferences", fail_upsert)

    result = service.get_user_preferences(USER_ID, access_token="caller-jwt")
    assert result.user_id == USER_ID
    assert [p.notification_type for p in result.preferences] == list(CANONICAL_NOTIFICATION_TYPES)
    for pref in result.preferences:
        assert pref.email_enabled is True
        assert pref.in_app_enabled is True
        assert pref.frequency == NotificationFrequency.IMMEDIATE
        assert pref.updated_at is None
    assert upsert_called is False


def test_service_merges_corrupted_legacy_and_duplicate_rows_safely():
    corrupted_rows = [
        # Unknown legacy type -> ignored cleanly
        {
            "notification_type": "legacy_sms_alerts",
            "email_enabled": False,
            "in_app_enabled": False,
            "frequency": "none",
        },
        # Invalid frequency -> falls back to IMMEDIATE while keeping valid channel flags
        {
            "notification_type": "grades",
            "email_enabled": False,
            "in_app_enabled": True,
            "frequency": "every_minute",
            "updated_at": "2026-12-28T10:00:00+00:00",
        },
        # Missing frequency + non-boolean channel flags -> safe fallback without crash
        {
            "notification_type": "course_updates",
            "email_enabled": "yes",
            "in_app_enabled": 0,
        },
        # Null frequency -> falls back to IMMEDIATE
        {
            "notification_type": "submissions",
            "email_enabled": True,
            "in_app_enabled": False,
            "frequency": None,
        },
        # Duplicate entries for assignment_reminders -> deterministic latest-wins, no duplicates
        {
            "notification_type": "assignment_reminders",
            "email_enabled": True,
            "in_app_enabled": True,
            "frequency": "daily",
            "updated_at": "2026-12-28T09:00:00+00:00",
        },
        {
            "notification_type": "assignment_reminders",
            "email_enabled": False,
            "in_app_enabled": True,
            "frequency": "weekly",
            "updated_at": "2026-12-29T09:00:00+00:00",
        },
    ]

    merged = service._merge_with_defaults(corrupted_rows)
    assert len(merged) == len(CANONICAL_NOTIFICATION_TYPES)
    assert [p.notification_type for p in merged] == list(CANONICAL_NOTIFICATION_TYPES)

    by_type = {p.notification_type: p for p in merged}
    assert by_type[NotificationType.GRADES].email_enabled is False
    assert by_type[NotificationType.GRADES].in_app_enabled is True
    assert by_type[NotificationType.GRADES].frequency == NotificationFrequency.IMMEDIATE

    assert by_type[NotificationType.COURSE_UPDATES].email_enabled is True
    assert by_type[NotificationType.COURSE_UPDATES].in_app_enabled is True
    assert by_type[NotificationType.COURSE_UPDATES].frequency == NotificationFrequency.IMMEDIATE

    assert by_type[NotificationType.SUBMISSIONS].in_app_enabled is False
    assert by_type[NotificationType.SUBMISSIONS].frequency == NotificationFrequency.IMMEDIATE

    assert by_type[NotificationType.ASSIGNMENT_REMINDERS].email_enabled is False
    assert by_type[NotificationType.ASSIGNMENT_REMINDERS].frequency == NotificationFrequency.WEEKLY
    assert by_type[NotificationType.ASSIGNMENT_REMINDERS].updated_at == "2026-12-29T09:00:00+00:00"

    # Untouched canonical type gets clean defaults
    assert by_type[NotificationType.SYSTEM_ALERTS].email_enabled is True
    assert by_type[NotificationType.SYSTEM_ALERTS].updated_at is None


def test_service_partial_put_preserves_stored_types_and_full_put_skips_extra_read(monkeypatch):
    list_calls = 0
    stored = {
        "course_updates": {
            "notification_type": "course_updates",
            "email_enabled": False,
            "in_app_enabled": True,
            "frequency": "weekly",
            "updated_at": "2026-12-25T10:00:00+00:00",
        }
    }

    def fake_list(user_id, *, access_token):
        nonlocal list_calls
        list_calls += 1
        return list(stored.values())

    def fake_upsert(user_id, rows, *, access_token):
        saved = []
        for row in rows:
            item = {**row, "updated_at": "2026-12-29T11:00:00+00:00"}
            stored[row["notification_type"]] = item
            saved.append(item)
        return saved

    monkeypatch.setattr(repo, "list_user_preferences", fake_list)
    monkeypatch.setattr(repo, "upsert_user_preferences", fake_upsert)

    # Partial PUT (1 type) -> reads existing rows to preserve untouched 'course_updates'
    partial_res = service.update_user_preferences(
        USER_ID,
        [
            NotificationPreferenceItem(
                notification_type=NotificationType.GRADES,
                email_enabled=False,
                in_app_enabled=False,
                frequency=NotificationFrequency.NONE,
            )
        ],
        access_token="caller-jwt",
    )
    assert list_calls == 1
    by_type = {p.notification_type: p for p in partial_res.preferences}
    assert by_type[NotificationType.GRADES].frequency == NotificationFrequency.NONE
    assert by_type[NotificationType.COURSE_UPDATES].frequency == NotificationFrequency.WEEKLY
    assert by_type[NotificationType.SUBMISSIONS].frequency == NotificationFrequency.IMMEDIATE

    # Full 5-type PUT -> does NOT trigger an extra list_user_preferences read
    all_five = [
        NotificationPreferenceItem(
            notification_type=ntype,
            email_enabled=True,
            in_app_enabled=False,
            frequency=NotificationFrequency.DAILY,
        )
        for ntype in CANONICAL_NOTIFICATION_TYPES
    ]
    full_res = service.update_user_preferences(USER_ID, all_five, access_token="caller-jwt")
    assert list_calls == 1  # unchanged!
    assert all(p.frequency == NotificationFrequency.DAILY for p in full_res.preferences)


def test_service_patch_merges_defaults_stored_values_and_reflects_latest_updated_at(monkeypatch):
    stored = {
        "grades": {
            "notification_type": "grades",
            "email_enabled": True,
            "in_app_enabled": False,
            "frequency": "daily",
            "updated_at": "2026-12-28T08:00:00+00:00",
        },
        "system_alerts": {
            "notification_type": "system_alerts",
            "email_enabled": False,
            "in_app_enabled": True,
            "frequency": "weekly",
            "updated_at": "2026-12-28T08:00:00+00:00",
        },
    }
    timestamps = iter(["2026-12-29T10:00:00+00:00", "2026-12-29T10:05:00+00:00"])

    monkeypatch.setattr(repo, "list_user_preferences", lambda *_, **__: list(stored.values()))

    def fake_upsert(user_id, rows, *, access_token):
        ts = next(timestamps)
        saved = []
        for row in rows:
            item = {**row, "updated_at": ts}
            stored[row["notification_type"]] = item
            saved.append(item)
        return saved

    monkeypatch.setattr(repo, "upsert_user_preferences", fake_upsert)

    # First patch: 1 field on existing 'grades' + 1 field on never-saved 'submissions'
    res1 = service.patch_user_preferences(
        USER_ID,
        [
            NotificationPreferencePatchItem(
                notification_type=NotificationType.GRADES,
                email_enabled=False,
            ),
            NotificationPreferencePatchItem(
                notification_type=NotificationType.SUBMISSIONS,
                frequency=NotificationFrequency.NONE,
            ),
        ],
        access_token="caller-jwt",
    )
    by_type1 = {p.notification_type: p for p in res1.preferences}
    # Existing 'grades' kept in_app_enabled=False and frequency=daily
    assert by_type1[NotificationType.GRADES].email_enabled is False
    assert by_type1[NotificationType.GRADES].in_app_enabled is False
    assert by_type1[NotificationType.GRADES].frequency == NotificationFrequency.DAILY
    assert by_type1[NotificationType.GRADES].updated_at == "2026-12-29T10:00:00+00:00"
    # Never-saved 'submissions' kept default True channels while setting frequency=none
    assert by_type1[NotificationType.SUBMISSIONS].email_enabled is True
    assert by_type1[NotificationType.SUBMISSIONS].in_app_enabled is True
    assert by_type1[NotificationType.SUBMISSIONS].frequency == NotificationFrequency.NONE
    # Untouched stored 'system_alerts' remained intact
    assert by_type1[NotificationType.SYSTEM_ALERTS].frequency == NotificationFrequency.WEEKLY

    # Repeated idempotent patch overwrites cleanly and advances updated_at
    res2 = service.patch_user_preferences(
        USER_ID,
        [
            NotificationPreferencePatchItem(
                notification_type=NotificationType.GRADES,
                email_enabled=False,
            )
        ],
        access_token="caller-jwt",
    )
    grades2 = next(p for p in res2.preferences if p.notification_type == NotificationType.GRADES)
    assert grades2.updated_at == "2026-12-29T10:05:00+00:00"

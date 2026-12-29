"""Cross-component integration, SQL schema contract, and optional live Supabase DB/RLS tests (US #90 / Task #128).

How to run optional live Supabase DB/RLS integration tests (never commit real credentials):
    export RUN_LIVE_DB_TESTS=1
    export SUPABASE_URL="https://<your-project>.supabase.co"
    export SUPABASE_KEY="<your-anon-key>"
    export LIVE_TEST_USER_A_JWT="<valid-supabase-jwt-for-user-a>"
    # Optional (enables cross-user RLS verification):
    export LIVE_TEST_USER_B_JWT="<valid-supabase-jwt-for-user-b>"
    pytest -v -m integration tests/test_notification_preferences_integration.py
"""
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import supabase_client
from app.main import app
from app.models.notification_preference import (
    CANONICAL_NOTIFICATION_TYPES,
    NotificationFrequency,
    NotificationType,
)

client = TestClient(app)

USER_A_ID = "11111111-1111-1111-1111-111111111111"
USER_B_ID = "22222222-2222-2222-2222-222222222222"
USER_C_ID = "33333333-3333-3333-3333-333333333333"

USER_A_HEADERS = {"Authorization": "Bearer user-a-jwt"}
USER_B_HEADERS = {"Authorization": "Bearer user-b-jwt"}
USER_C_HEADERS = {"Authorization": "Bearer user-c-jwt"}
INTERNAL_SECRET = "integration-internal-secret"
INTERNAL_HEADERS = {"X-Internal-Service-Key": INTERNAL_SECRET}


def _mock_multi_user_auth(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "anon-public-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-role-secret")
    monkeypatch.setenv("INTERNAL_SERVICE_KEY", INTERNAL_SECRET)

    tokens = {
        "user-a-jwt": {"id": USER_A_ID, "role": "authenticated"},
        "user-b-jwt": {"id": USER_B_ID, "role": "authenticated"},
        "user-c-jwt": {"id": USER_C_ID, "role": "authenticated"},
    }
    monkeypatch.setattr(supabase_client, "get_authenticated_user", lambda tok: tokens.get(tok))


class MultiUserPostgRESTFake:
    """In-memory PostgREST fake simulating RLS per-user isolation for integration tests."""

    def __init__(self):
        self.preferences: dict[tuple[str, str], dict] = {}
        self.notifications: list[dict] = []

    def install(self, monkeypatch):
        token_to_uid = {
            "Bearer user-a-jwt": USER_A_ID,
            "Bearer user-b-jwt": USER_B_ID,
            "Bearer user-c-jwt": USER_C_ID,
        }

        def fake_get(url, headers, timeout):
            parsed = urlsplit(url)
            table = parsed.path.rsplit("/", 1)[-1]
            params = parse_qs(parsed.query)
            if table == "notification_preferences":
                caller_uid = token_to_uid.get(headers.get("Authorization", ""))
                user_filter = params.get("user_id", [""])[0].removeprefix("eq.")
                type_filter = params.get("notification_type", [""])[0].removeprefix("eq.")
                matched = [
                    dict(row)
                    for (uid, ntype), row in self.preferences.items()
                    if (caller_uid is None or uid == caller_uid)
                    and (not user_filter or uid == user_filter)
                    and (not type_filter or ntype == type_filter)
                ]
                return httpx.Response(200, json=matched, request=httpx.Request("GET", url))
            raise AssertionError(f"Unexpected GET to {url}")

        def fake_post(url, json, headers, timeout):
            parsed = urlsplit(url)
            table = parsed.path.rsplit("/", 1)[-1]
            if table == "notification_preferences":
                caller_uid = token_to_uid.get(headers.get("Authorization", ""))
                items = json if isinstance(json, list) else [json]
                saved = []
                for item in items:
                    if caller_uid is not None and item["user_id"] != caller_uid:
                        return httpx.Response(
                            403,
                            text="new row violates row-level security policy",
                            request=httpx.Request("POST", url),
                        )
                    stored = {
                        "user_id": item["user_id"],
                        "notification_type": item["notification_type"],
                        "email_enabled": item["email_enabled"],
                        "in_app_enabled": item["in_app_enabled"],
                        "frequency": item["frequency"],
                        "updated_at": "2026-12-29T11:30:00+00:00",
                    }
                    self.preferences[(stored["user_id"], stored["notification_type"])] = stored
                    saved.append(dict(stored))
                return httpx.Response(200, json=saved, request=httpx.Request("POST", url))
            if table == "notifications":
                notif = {
                    "id": len(self.notifications) + 1,
                    "is_read": False,
                    "read_at": None,
                    "created_at": "2026-12-29T11:35:00+00:00",
                    **json,
                }
                self.notifications.append(notif)
                return httpx.Response(201, json=[notif], request=httpx.Request("POST", url))
            raise AssertionError(f"Unexpected POST to {url}")

        monkeypatch.setattr(supabase_client.httpx, "get", fake_get)
        monkeypatch.setattr(supabase_client.httpx, "post", fake_post)
        return self


# ====================================================================
# C. API & Cross-Component Integration Tests
# ====================================================================


def test_malformed_db_response_returns_502_with_generic_message_on_get_put_patch(monkeypatch):
    _mock_multi_user_auth(monkeypatch)
    monkeypatch.setattr(
        supabase_client.httpx,
        "get",
        lambda url, **__: httpx.Response(
            200,
            json={"internal_leak": "unexpected-object"},
            request=httpx.Request("GET", url),
        ),
    )
    monkeypatch.setattr(
        supabase_client.httpx,
        "post",
        lambda url, **__: httpx.Response(
            200,
            json=["not-a-dict-internal-leak"],
            request=httpx.Request("POST", url),
        ),
    )

    r_get = client.get("/api/analytics/notification-preferences", headers=USER_A_HEADERS)
    assert r_get.status_code == 502
    assert r_get.json() == {"detail": "Database returned an invalid response"}
    assert "internal_leak" not in r_get.text

    r_put = client.put(
        "/api/analytics/notification-preferences",
        headers=USER_A_HEADERS,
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
    assert r_put.status_code == 502
    assert r_put.json() == {"detail": "Database returned an invalid response"}
    assert "not-a-dict-internal-leak" not in r_put.text

    r_patch = client.patch(
        "/api/analytics/notification-preferences",
        headers=USER_A_HEADERS,
        json={"preferences": [{"notification_type": "grades", "email_enabled": False}]},
    )
    assert r_patch.status_code == 502
    assert r_patch.json() == {"detail": "Database returned an invalid response"}


def test_multi_user_isolation_and_brand_new_third_user_defaults(monkeypatch):
    _mock_multi_user_auth(monkeypatch)
    MultiUserPostgRESTFake().install(monkeypatch)

    # User A (student) disables grades & sets course_updates to weekly
    r_a = client.put(
        "/api/analytics/notification-preferences",
        headers=USER_A_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": False,
                    "in_app_enabled": False,
                    "frequency": "none",
                },
                {
                    "notification_type": "course_updates",
                    "email_enabled": True,
                    "in_app_enabled": False,
                    "frequency": "weekly",
                },
            ]
        },
    )
    assert r_a.status_code == 200

    # User B (lecturer) sets conflicting preferences on the same types
    r_b = client.put(
        "/api/analytics/notification-preferences",
        headers=USER_B_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "daily",
                },
                {
                    "notification_type": "submissions",
                    "email_enabled": False,
                    "in_app_enabled": True,
                    "frequency": "immediate",
                },
            ]
        },
    )
    assert r_b.status_code == 200

    # Re-read User A: User B's writes did not alter User A
    prefs_a = {
        p["notification_type"]: p
        for p in client.get("/api/analytics/notification-preferences", headers=USER_A_HEADERS)
        .json()["preferences"]
    }
    assert prefs_a["grades"]["frequency"] == "none"
    assert prefs_a["course_updates"]["frequency"] == "weekly"
    assert prefs_a["submissions"]["email_enabled"] is True

    # Re-read User B: User A's writes did not alter User B
    prefs_b = {
        p["notification_type"]: p
        for p in client.get("/api/analytics/notification-preferences", headers=USER_B_HEADERS)
        .json()["preferences"]
    }
    assert prefs_b["grades"]["frequency"] == "daily"
    assert prefs_b["submissions"]["email_enabled"] is False
    assert prefs_b["course_updates"]["frequency"] == "immediate"

    # Brand-new User C receives clean defaults unaffected by Users A & B
    prefs_c = client.get(
        "/api/analytics/notification-preferences", headers=USER_C_HEADERS
    ).json()["preferences"]
    assert len(prefs_c) == len(CANONICAL_NOTIFICATION_TYPES)
    assert all(
        p["email_enabled"] is True
        and p["in_app_enabled"] is True
        and p["frequency"] == "immediate"
        and p["updated_at"] is None
        for p in prefs_c
    )


def test_full_ac2_grade_delivery_respects_all_preference_transitions(monkeypatch):
    _mock_multi_user_auth(monkeypatch)
    MultiUserPostgRESTFake().install(monkeypatch)

    grade_payload = {
        "user_id": USER_A_ID,
        "course_id": "cs101",
        "assignment_id": "hw1",
        "grade": 97,
    }

    # 1. Brand-new user (no saved preference rows) -> defaults allow creation (201)
    r_default = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json=grade_payload,
    )
    assert r_default.status_code == 201
    assert r_default.json()["created"] is True

    # 2. Disabling an unrelated type (course_updates) does NOT block grade notifications
    client.put(
        "/api/analytics/notification-preferences",
        headers=USER_A_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "course_updates",
                    "email_enabled": False,
                    "in_app_enabled": False,
                    "frequency": "none",
                }
            ]
        },
    )
    r_unrelated = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json=grade_payload,
    )
    assert r_unrelated.status_code == 201
    assert r_unrelated.json()["created"] is True

    # 3. Setting grades frequency='none' (even with in_app_enabled=True) -> skipped (200)
    client.put(
        "/api/analytics/notification-preferences",
        headers=USER_A_HEADERS,
        json={
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": True,
                    "in_app_enabled": True,
                    "frequency": "none",
                }
            ]
        },
    )
    r_freq_none = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json=grade_payload,
    )
    assert r_freq_none.status_code == 200
    assert r_freq_none.json()["created"] is False
    assert r_freq_none.json()["skipped"] is True

    # 4. Setting grades in_app_enabled=False with frequency='immediate' -> skipped (200)
    client.put(
        "/api/analytics/notification-preferences",
        headers=USER_A_HEADERS,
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
    r_in_app_off = client.post(
        "/api/analytics/notifications/grades",
        headers=INTERNAL_HEADERS,
        json=grade_payload,
    )
    assert r_in_app_off.status_code == 200
    assert r_in_app_off.json()["created"] is False
    assert r_in_app_off.json()["skipped"] is True

    # 5. Setting grades to daily/weekly with in_app_enabled=True -> creates immediate notification
    # (matches documented deferred digest-batching behavior in notifications_service.py)
    for freq in ("daily", "weekly"):
        client.patch(
            "/api/analytics/notification-preferences",
            headers=USER_A_HEADERS,
            json={
                "preferences": [
                    {
                        "notification_type": "grades",
                        "in_app_enabled": True,
                        "frequency": freq,
                    }
                ]
            },
        )
        r_digest = client.post(
            "/api/analytics/notifications/grades",
            headers=INTERNAL_HEADERS,
            json=grade_payload,
        )
        assert r_digest.status_code == 201
        assert r_digest.json()["created"] is True


def test_user_id_query_param_validates_uuid_format_and_allows_self_on_all_verbs(monkeypatch):
    _mock_multi_user_auth(monkeypatch)
    MultiUserPostgRESTFake().install(monkeypatch)

    put_body = {
        "preferences": [
            {
                "notification_type": "grades",
                "email_enabled": True,
                "in_app_enabled": True,
                "frequency": "immediate",
            }
        ]
    }
    patch_body = {"preferences": [{"notification_type": "grades", "email_enabled": False}]}

    # Invalid UUID -> 422 on all 3 verbs
    assert (
        client.get(
            "/api/analytics/notification-preferences?user_id=not-a-uuid",
            headers=USER_A_HEADERS,
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/analytics/notification-preferences?user_id=not-a-uuid",
            headers=USER_A_HEADERS,
            json=put_body,
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "/api/analytics/notification-preferences?user_id=not-a-uuid",
            headers=USER_A_HEADERS,
            json=patch_body,
        ).status_code
        == 422
    )

    # Matching own UUID -> 200 on all 3 verbs
    assert (
        client.get(
            f"/api/analytics/notification-preferences?user_id={USER_A_ID}",
            headers=USER_A_HEADERS,
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/analytics/notification-preferences?user_id={USER_A_ID}",
            headers=USER_A_HEADERS,
            json=put_body,
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/analytics/notification-preferences?user_id={USER_A_ID}",
            headers=USER_A_HEADERS,
            json=patch_body,
        ).status_code
        == 200
    )


# ====================================================================
# D1. Database Schema / SQL Migration Contract Tests
# ====================================================================


def _locate_preferences_sql() -> Path | None:
    env_override = os.getenv("NOTIFICATION_PREFERENCES_SQL_PATH", "").strip()
    candidates = [
        Path(env_override) if env_override else None,
        Path(__file__).resolve().parents[2] / "supabase" / "002_notification_preferences.sql",
        Path("/supabase/002_notification_preferences.sql"),
    ]
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            return candidate
    return None


def _load_preferences_sql() -> str:
    sql_path = _locate_preferences_sql()
    if sql_path is None:
        pytest.skip(
            "supabase/002_notification_preferences.sql is not mounted in this container; "
            "run from the monorepo checkout or mount ./supabase:/supabase:ro to execute SQL contract tests"
        )
    return sql_path.read_text(encoding="utf-8")


def test_sql_migration_enums_match_pydantic_models_one_to_one():
    sql = _load_preferences_sql()

    type_match = re.search(
        r"notification_type\s+in\s*\(([^)]+)\)",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    assert type_match is not None, "Missing notification_type CHECK constraint in SQL migration"
    sql_types = set(re.findall(r"'([a-z_]+)'", type_match.group(1)))
    model_types = {t.value for t in NotificationType}
    assert sql_types == model_types

    freq_match = re.search(
        r"frequency\s+in\s*\(([^)]+)\)",
        sql,
        flags=re.IGNORECASE | re.DOTALL,
    )
    assert freq_match is not None, "Missing frequency CHECK constraint in SQL migration"
    sql_freqs = set(re.findall(r"'([a-z_]+)'", freq_match.group(1)))
    model_freqs = {f.value for f in NotificationFrequency}
    assert sql_freqs == model_freqs


def test_sql_migration_is_idempotent_and_enforces_rls_and_unique_constraint():
    sql_lower = _load_preferences_sql().lower()

    # Idempotency guards
    assert "create table if not exists public.notification_preferences" in sql_lower
    assert "create index if not exists" in sql_lower
    assert "create or replace function" in sql_lower
    assert "drop trigger if exists" in sql_lower
    assert "drop policy if exists" in sql_lower

    # Unique constraint on (user_id, notification_type)
    assert re.search(
        r"unique\s*\(\s*user_id\s*,\s*notification_type\s*\)",
        sql_lower,
    )

    # RLS enabled & anon revoked
    assert "alter table public.notification_preferences enable row level security" in sql_lower
    assert "revoke all on table public.notification_preferences from anon" in sql_lower

    # SELECT, INSERT, UPDATE policies strictly scoped to auth.uid() = user_id (with WITH CHECK on writes)
    select_policy = re.search(
        r"create policy.+?for select.+?using\s*\(\(select auth\.uid\(\)\)\s*=\s*user_id\)",
        sql_lower,
        flags=re.DOTALL,
    )
    insert_policy = re.search(
        r"create policy.+?for insert.+?with check\s*\(\(select auth\.uid\(\)\)\s*=\s*user_id\)",
        sql_lower,
        flags=re.DOTALL,
    )
    update_policy = re.search(
        r"create policy.+?for update.+?using\s*\(\(select auth\.uid\(\)\)\s*=\s*user_id\).+?with check\s*\(\(select auth\.uid\(\)\)\s*=\s*user_id\)",
        sql_lower,
        flags=re.DOTALL,
    )
    assert select_policy is not None, "Missing RLS SELECT policy scoped to auth.uid() = user_id"
    assert insert_policy is not None, "Missing RLS INSERT policy with WITH CHECK (auth.uid() = user_id)"
    assert update_policy is not None, "Missing RLS UPDATE policy with USING and WITH CHECK (auth.uid() = user_id)"


# ====================================================================
# D2. Optional Live Supabase DB & RLS Integration Tests
# ====================================================================


def _require_live_db_env() -> dict[str, str]:
    if os.getenv("RUN_LIVE_DB_TESTS", "").strip() != "1":
        pytest.skip("Live Supabase DB tests disabled (set RUN_LIVE_DB_TESTS=1 to run)")
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_KEY", "").strip()
    jwt_a = os.getenv("LIVE_TEST_USER_A_JWT", "").strip()
    if not url or not key or "your_" in url or "your_" in key or not jwt_a:
        pytest.skip(
            "Missing live DB env vars: SUPABASE_URL, SUPABASE_KEY, and LIVE_TEST_USER_A_JWT are required"
        )
    return {
        "url": url.rstrip("/"),
        "key": key,
        "jwt_a": jwt_a,
        "jwt_b": os.getenv("LIVE_TEST_USER_B_JWT", "").strip(),
    }


@pytest.mark.integration
def test_live_supabase_preferences_roundtrip_idempotency_and_rls():
    cfg = _require_live_db_env()
    headers_a = {"Authorization": f"Bearer {cfg['jwt_a']}"}

    initial_res = client.get("/api/analytics/notification-preferences", headers=headers_a)
    assert initial_res.status_code == 200
    original = initial_res.json()["preferences"]
    original_grades = next(p for p in original if p["notification_type"] == "grades")

    try:
        # 1. PUT + idempotent re-PUT
        toggled_email = not original_grades["email_enabled"]
        put_payload = {
            "preferences": [
                {
                    "notification_type": "grades",
                    "email_enabled": toggled_email,
                    "in_app_enabled": True,
                    "frequency": "daily",
                }
            ]
        }
        r_put1 = client.put(
            "/api/analytics/notification-preferences", headers=headers_a, json=put_payload
        )
        r_put2 = client.put(
            "/api/analytics/notification-preferences", headers=headers_a, json=put_payload
        )
        assert r_put1.status_code == 200
        assert r_put2.status_code == 200

        # 2. PATCH single field and verify persistence via GET
        r_patch = client.patch(
            "/api/analytics/notification-preferences",
            headers=headers_a,
            json={"preferences": [{"notification_type": "grades", "frequency": "weekly"}]},
        )
        assert r_patch.status_code == 200

        r_get = client.get("/api/analytics/notification-preferences", headers=headers_a)
        assert r_get.status_code == 200
        persisted_grades = next(
            p for p in r_get.json()["preferences"] if p["notification_type"] == "grades"
        )
        assert persisted_grades["email_enabled"] is toggled_email
        assert persisted_grades["frequency"] == "weekly"

        # 3. Cross-user RLS verification when LIVE_TEST_USER_B_JWT is also configured
        if cfg["jwt_b"]:
            headers_b = {"Authorization": f"Bearer {cfg['jwt_b']}"}
            user_b_id = client.get(
                "/api/analytics/notification-preferences", headers=headers_b
            ).json()["user_id"]

            # API-level guard rejects cross-user query
            assert (
                client.get(
                    f"/api/analytics/notification-preferences?user_id={user_b_id}",
                    headers=headers_a,
                ).status_code
                == 403
            )

            # Direct PostgREST RLS guard: User A's JWT cannot read or insert User B's rows
            rls_select = supabase_client.select(
                "notification_preferences",
                f"select=*&user_id=eq.{user_b_id}",
                access_token=cfg["jwt_a"],
            )
            assert rls_select == []

            with pytest.raises(httpx.HTTPStatusError) as exc_info:
                supabase_client.upsert(
                    "notification_preferences",
                    [
                        {
                            "user_id": user_b_id,
                            "notification_type": "grades",
                            "email_enabled": False,
                            "in_app_enabled": False,
                            "frequency": "none",
                        }
                    ],
                    on_conflict="user_id,notification_type",
                    access_token=cfg["jwt_a"],
                )
            assert exc_info.value.response.status_code in (401, 403)
    finally:
        # Restore User A's original grades preference
        client.put(
            "/api/analytics/notification-preferences",
            headers=headers_a,
            json={
                "preferences": [
                    {
                        "notification_type": "grades",
                        "email_enabled": original_grades["email_enabled"],
                        "in_app_enabled": original_grades["in_app_enabled"],
                        "frequency": original_grades["frequency"],
                    }
                ]
            },
        )

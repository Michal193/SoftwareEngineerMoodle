"""AB#205, AB#209, AB#212, AB#215: admin endpoints and the active-account guard.
Fakes only: no real Supabase or database."""
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.account_guard import get_account_repository
from app.api.admin_routes import get_admin_store, get_provisioner_factory
from app.api.profile_routes import get_identity_repository, get_profile_repository
from app.main import app
from app.services import user_admin

client = TestClient(app)
AUTH = {"Authorization": "Bearer test-only-token"}
SAMPLE = (Path(__file__).parent / "fixtures" / "sample_users_import.csv").read_bytes()
TARGET = {"id": "user-2", "first_name": "Noa", "last_name": "Cohen", "national_id": "000000018",
          "email": "noa@example.test", "role": "student", "status": "active"}


class FakeStore:
    def __init__(self):
        self.users = {"user-2": dict(TARGET), "admin-2": {**TARGET, "id": "admin-2", "role": "admin"}}
        self.calls, self.actors = [], []

    def existing_national_ids(self, ids):
        return {"757491188"} & ids

    def national_id_exists(self, national_id):
        return False

    def search_users(self, query, limit=50):
        self.calls.append(("search", query))
        return [u for u in self.users.values() if query.lower() in u["email"]]

    def get_user(self, user_id):
        return self.users.get(user_id)

    def set_status(self, user_id, status):
        self.calls.append(("status", user_id, status))
        self.users[user_id]["status"] = status
        return dict(self.users[user_id])

    def set_role(self, user_id, role):
        self.calls.append(("role", user_id, role))

    def revoke_sessions(self, user_id):
        self.calls.append(("revoke", user_id))
        return True


@pytest.fixture
def setup():
    store = FakeStore()
    state = {"role": "admin", "status": "active", "store": store, "created": []}

    class Identity:
        def current_user(self, token):
            return {"id": "admin-1"}

    class Accounts:
        def own_account(self, token, user_id):
            return {"role": state["role"], "status": state["status"]}

    @contextmanager
    def connect(actor_id=None):
        store.actors.append(actor_id)
        yield store

    class Provisioner:
        def __init__(self, store):
            pass

        def create_user(self, row):
            state["created"].append(row["national_id"])
            return "created", ""

    app.dependency_overrides.update({get_identity_repository: Identity, get_account_repository: Accounts,
                                     get_admin_store: lambda: connect,
                                     get_provisioner_factory: lambda: Provisioner})
    yield state
    for dep in (get_identity_repository, get_admin_store, get_provisioner_factory):
        app.dependency_overrides.pop(dep, None)


def upload(path, content=SAMPLE):
    return client.post(path, headers=AUTH, files={"file": ("users.csv", content, "text/csv")})


def test_admin_endpoints_require_login():
    assert client.post("/api/core/admin/users/import/preview").status_code == 401
    assert client.get("/api/core/admin/users?q=no").status_code == 401


@pytest.mark.parametrize("role, status, code", [("student", "active", 403), ("lecturer", "active", 403),
                                                ("admin", "inactive", 403), ("admin", "blocked", 403)])
def test_only_active_admins(setup, role, status, code):
    setup.update(role=role, status=status)
    response = upload("/api/core/admin/users/import/preview")
    assert response.status_code == code
    assert setup["created"] == []


def test_inactive_admin_gets_account_inactive_code(setup):
    setup.update(status="inactive")
    response = client.get("/api/core/admin/users?q=noa", headers=AUTH)
    assert response.json()["detail"]["code"] == "ACCOUNT_INACTIVE"


def test_preview_marks_database_duplicates_and_writes_nothing(setup):
    response = upload("/api/core/admin/users/import/preview")
    assert response.status_code == 200
    assert response.json()["summary"] == {"total": 14, "valid": 7, "error": 5, "duplicate": 2}
    assert setup["created"] == [] and setup["store"].calls == []


def test_preview_rejects_bad_file(setup):
    response = upload("/api/core/admin/users/import/preview", b"a,b\n1,2\n")
    assert response.status_code == 400
    assert "חסרות עמודות חובה" in response.json()["detail"]


def test_import_creates_only_valid_rows_and_records_actor(setup):
    response = upload("/api/core/admin/users/import")
    assert response.status_code == 200
    body = response.json()
    assert body["summary"] == {"imported": 7, "skipped": 2, "rejected": 5, "total": 14}
    assert len(setup["created"]) == 7
    assert setup["store"].actors == [None] + ["admin-1"] * 7


def test_unavailable_store_is_503(setup):
    @contextmanager
    def broken(actor_id=None):
        raise user_admin.AccountUnavailable()
        yield
    app.dependency_overrides[get_admin_store] = lambda: broken
    assert upload("/api/core/admin/users/import/preview").status_code == 503


def test_search_users(setup):
    response = client.get("/api/core/admin/users?q=noa", headers=AUTH)
    assert response.status_code == 200
    assert [u["id"] for u in response.json()["users"]] == ["user-2", "admin-2"]
    assert client.get("/api/core/admin/users?q=n", headers=AUTH).json() == {"users": []}


def test_deactivate_user_revokes_sessions(setup):
    response = client.put("/api/core/admin/users/user-2/status", headers=AUTH, json={"status": "inactive"})
    assert response.status_code == 200
    assert response.json()["user"]["status"] == "inactive"
    assert response.json()["sessions_revoked"] is True
    assert setup["store"].calls == [("status", "user-2", "inactive"), ("revoke", "user-2")]
    assert setup["store"].actors == ["admin-1"]


def test_deactivating_a_legacy_blocked_account_stores_the_new_value(setup):
    setup["store"].users["user-2"]["status"] = "blocked"
    response = client.put("/api/core/admin/users/user-2/status", headers=AUTH, json={"status": "inactive"})
    assert response.json()["user"]["status"] == "inactive"


@pytest.mark.parametrize("old_status", ["inactive", "blocked"])
def test_reactivate_user(setup, old_status):
    setup["store"].users["user-2"]["status"] = old_status
    response = client.put("/api/core/admin/users/user-2/status", headers=AUTH, json={"status": "active"})
    assert response.json()["user"]["status"] == "active"
    assert ("revoke", "user-2") not in setup["store"].calls


@pytest.mark.parametrize("user_id, code", [("admin-1", 409), ("admin-2", 409), ("nobody", 404)])
def test_cannot_deactivate_self_admin_or_missing(setup, user_id, code):
    response = client.put(f"/api/core/admin/users/{user_id}/status", headers=AUTH, json={"status": "inactive"})
    assert response.status_code == code
    assert not any(c[0] == "status" for c in setup["store"].calls)


@pytest.mark.parametrize("body", [{"status": "blocked"}, {"status": "Inactive"}, {"status": True}, {"status": None},
                                  {"blocked": True}, {"status": "active", "role": "admin"}, {}])
def test_status_accepts_only_the_two_legal_values(setup, body):
    response = client.put("/api/core/admin/users/user-2/status", headers=AUTH, json=body)
    assert response.status_code == 422
    assert setup["store"].calls == []


def test_status_change_requires_an_admin(setup):
    url, body = "/api/core/admin/users/user-2/status", {"status": "inactive"}
    assert client.put(url, json=body).status_code == 401
    setup.update(role="lecturer")
    assert client.put(url, headers=AUTH, json=body).status_code == 403
    assert setup["store"].calls == []


def test_inactive_user_loses_profile_access_on_next_request(setup):
    """AB#215: the token is still valid, but the current status is inactive."""
    class Profiles:
        def get_profile(self, token, user_id):
            return {"full_name": "x", "national_id": "x", "academic_email": "x", "mobile": ""}
    app.dependency_overrides[get_profile_repository] = Profiles
    try:
        setup.update(role="student")
        assert client.get("/api/core/profile", headers=AUTH).status_code == 200
        setup.update(status="inactive")
        response = client.get("/api/core/profile", headers=AUTH)
        assert response.status_code == 403
        assert response.json()["detail"] == {"code": "ACCOUNT_INACTIVE", "message": "חשבונך נחסם, פנה למזכירות"}
    finally:
        app.dependency_overrides.pop(get_profile_repository, None)


def test_change_status_service_rules():
    store = FakeStore()
    with pytest.raises(user_admin.CannotChangeStatus):
        user_admin.change_status("user-2", "user-2", "inactive", store)
    assert user_admin.require_admin({"role": "admin", "status": "active"})
    with pytest.raises(user_admin.NotAdmin):
        user_admin.require_active(None)

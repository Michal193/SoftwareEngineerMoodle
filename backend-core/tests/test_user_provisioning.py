"""AB#212: create_user by Supabase invitation - answers mapped to the contract statuses."""
import httpx
import pytest

from app.data import user_provisioning
from app.data.account_repository import SupabaseAccountRepository
from app.services.user_admin import AccountUnavailable

ROW = {"national_id": "000000018", "first_name": "Noa", "last_name": "Cohen",
       "email": "noa@example.test", "role": "lecturer"}


class Store:
    def __init__(self, exists=False):
        self.exists, self.roles = exists, []

    def national_id_exists(self, national_id):
        return self.exists

    def set_role(self, user_id, role):
        self.roles.append((user_id, role))


@pytest.fixture
def supabase(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-anon-key")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "test-service-key")
    monkeypatch.setattr(user_provisioning, "SERVICE_KEY_SECRET", user_provisioning.Path("/nonexistent"))
    answer = {"status": 200, "json": {"id": "new-user"}}
    sent = []

    def post(url, **kwargs):
        sent.append((url, kwargs))
        return httpx.Response(answer["status"], json=answer["json"], request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    return answer, sent


def test_created_sends_metadata_and_sets_role(supabase):
    answer, sent = supabase
    store = Store()
    assert user_provisioning.SupabaseUserProvisioner(store).create_user(ROW) == ("created", "")
    url, kwargs = sent[0]
    assert url.endswith("/auth/v1/invite")
    assert kwargs["json"]["data"] == {"first_name": "Noa", "last_name": "Cohen", "national_id": "000000018"}
    assert "password" not in kwargs["json"]
    assert store.roles == [("new-user", "lecturer")]


def test_student_role_is_left_to_the_trigger(supabase):
    store = Store()
    user_provisioning.SupabaseUserProvisioner(store).create_user({**ROW, "role": "student"})
    assert store.roles == []


@pytest.mark.parametrize("status, json, exists, expected", [
    (422, {"msg": "A user with this email address has already been registered"}, False, "email_exists"),
    (500, {"msg": "Database error saving new user"}, True, "national_id_exists"),
    (500, {"msg": "Database error saving new user"}, False, "invalid"),
    (429, {}, False, "invalid"),
])
def test_error_answers(supabase, status, json, exists, expected):
    answer, _ = supabase
    answer.update(status=status, json=json)
    store = Store(exists)
    assert user_provisioning.SupabaseUserProvisioner(store).create_user(ROW)[0] == expected
    assert store.roles == []


def test_missing_service_key_is_unavailable(supabase, monkeypatch):
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY")
    assert not user_provisioning.is_configured()
    with pytest.raises(AccountUnavailable):
        user_provisioning.SupabaseUserProvisioner(Store()).create_user(ROW)


def test_own_account_reads_role_and_status_with_caller_token(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-anon-key")
    seen = {}

    def get(url, headers=None, params=None, timeout=None):
        seen.update(headers=headers, params=params)
        return httpx.Response(200, json=[{"role": "admin", "status": "active"}], request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "get", get)
    account = SupabaseAccountRepository().own_account("caller-token", "u1")
    assert account == {"role": "admin", "status": "active"}
    assert seen["headers"]["Authorization"] == "Bearer caller-token"
    assert seen["params"]["id"] == "eq.u1"

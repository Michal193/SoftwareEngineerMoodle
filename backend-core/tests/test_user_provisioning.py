"""AB#212: create_user without service_role - public email-link endpoint + trusted checks."""
import httpx
import pytest

from app.data import user_provisioning
from app.data.account_repository import SupabaseAccountRepository
from app.services.user_admin import AccountUnavailable

ROW = {"national_id": "000000018", "first_name": "Noa", "last_name": "Cohen",
       "email": "noa@example.test", "role": "lecturer"}


class Store:
    def __init__(self, email_taken=False, id_taken=False, new_id="new-user"):
        self.email_taken, self.id_taken, self.new_id = email_taken, id_taken, new_id
        self.roles = []

    def email_exists(self, email):
        return self.email_taken

    def national_id_exists(self, national_id):
        return self.id_taken

    def user_id_by_email(self, email):
        return self.new_id

    def get_user(self, user_id):
        return {"id": user_id, "email": ROW["email"], "national_id": ROW["national_id"],
                "role": "student", "status": "active"}

    def set_role(self, user_id, role):
        self.roles.append((user_id, role))


@pytest.fixture
def supabase(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-anon-key")
    answer = {"status": 200, "json": {}}
    sent = []

    def post(url, **kwargs):
        sent.append((url, kwargs))
        return httpx.Response(answer["status"], json=answer["json"], request=httpx.Request("POST", url))
    monkeypatch.setattr(httpx, "post", post)
    return answer, sent


def test_created_with_public_key_metadata_and_role(supabase):
    _, sent = supabase
    store = Store()
    assert user_provisioning.SupabaseUserProvisioner(store).create_user(ROW) == ("created", "")
    url, kwargs = sent[0]
    assert url.endswith("/auth/v1/otp")
    assert kwargs["headers"] == {"apikey": "test-anon-key"}       # never a service_role key
    assert kwargs["json"]["create_user"] is True
    assert kwargs["json"]["data"] == {"first_name": "Noa", "last_name": "Cohen", "national_id": "000000018"}
    assert "password" not in kwargs["json"]
    assert store.roles == [("new-user", "lecturer")]


def test_student_role_is_left_to_the_trigger(supabase):
    store = Store()
    user_provisioning.SupabaseUserProvisioner(store).create_user({**ROW, "role": "student"})
    assert store.roles == []


@pytest.mark.parametrize("store, expected", [
    (Store(email_taken=True), "email_exists"),
    (Store(id_taken=True), "national_id_exists"),
])
def test_existing_users_are_never_sent_a_link(supabase, store, expected):
    _, sent = supabase
    assert user_provisioning.SupabaseUserProvisioner(store).create_user(ROW)[0] == expected
    assert sent == []


@pytest.mark.parametrize("status, new_id, expected", [
    (500, "x", "invalid"), (429, "x", "invalid"), (200, None, "invalid"),
])
def test_error_answers(supabase, status, new_id, expected):
    answer, _ = supabase
    answer["status"] = status
    store = Store(new_id=new_id)
    assert user_provisioning.SupabaseUserProvisioner(store).create_user(ROW)[0] == expected
    assert store.roles == []


def test_missing_supabase_config_is_unavailable(supabase, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")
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

def test_racing_signup_must_not_receive_imported_staff_role(supabase, monkeypatch):
    store = Store()
    store.get_user = lambda user_id: {
        "id": user_id, "email": ROW["email"], "national_id": "000000026",
        "role": "student", "status": "active",
    }
    outcome, _ = user_provisioning.SupabaseUserProvisioner(store).create_user(ROW)
    assert outcome == "invalid"
    assert store.roles == []

@pytest.mark.parametrize("profile", [
    None,
    {**ROW, "role": "admin", "status": "active"},
    {**ROW, "role": "student", "status": "blocked"},
    {**ROW, "email": "different@example.test", "role": "student", "status": "active"},
])
def test_unverified_or_existing_privileged_profile_is_not_promoted(supabase, profile):
    store = Store()
    store.get_user = lambda user_id: profile
    assert user_provisioning.SupabaseUserProvisioner(store).create_user(ROW)[0] == "invalid"
    assert store.roles == []

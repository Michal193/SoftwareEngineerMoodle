"""Tests for #248 (server-side token age, 401 handling, login expiry cap) and
#258 (session cache: hit, miss, TTL, no wrong token cached, invalidation, size bound)."""
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.auth_routes import get_auth_repository
from app.data import identity_repository, token_age
from app.data.identity_repository import IdentityUnavailable, InvalidSession, SupabaseIdentityRepository
from app.data.session_cache import SessionCache, session_cache
from app.main import app

client = TestClient(app)
NOW = 1_800_000_000.0
UID = "11111111-2222-3333-4444-555555555555"


def jwt(**claims) -> str:
    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    return f"{part({'alg': 'HS256'})}.{part(claims)}.signature"


# ------------------------------------------------------------------ #248: token age

def test_policy_numbers():
    assert token_age.DEFAULT_ACCESS_TOKEN_MAX_AGE_SECONDS == 15 * 60
    assert token_age.TWO_FA_CODE_TTL_SECONDS == 5 * 60
    assert token_age.TWO_FA_CODE_TTL_SECONDS != token_age.max_age_seconds()  # the 2FA code does not follow the token


def test_a_fresh_token_is_accepted_and_one_older_than_15_minutes_is_not():
    assert not token_age.is_too_old(jwt(iat=NOW - 60), now=NOW)
    assert not token_age.is_too_old(jwt(iat=NOW - 900), now=NOW)       # exactly 15 minutes: still fine
    assert token_age.is_too_old(jwt(iat=NOW - 901), now=NOW)           # one second more: rejected
    assert token_age.is_too_old(jwt(iat=NOW - 3600), now=NOW)          # provider default of one hour


@pytest.mark.parametrize("token", ["not-a-jwt", "", "a.b.c", "a..c", jwt(iat="yesterday"), jwt(iat=True), jwt(exp=1)])
def test_tokens_without_a_readable_issue_time_are_left_to_the_provider(token):
    assert token_age.is_too_old(token, now=NOW) is False  # the provider still refuses non-tokens


def test_max_age_can_be_configured_but_bad_values_fall_back(monkeypatch):
    monkeypatch.setenv("ACCESS_TOKEN_MAX_AGE_SECONDS", "60")
    assert token_age.max_age_seconds() == 60
    for bad in ("abc", "0", "-5", ""):
        monkeypatch.setenv("ACCESS_TOKEN_MAX_AGE_SECONDS", bad)
        assert token_age.max_age_seconds() == 900


def test_seconds_left_uses_the_shorter_of_exp_and_max_age():
    assert token_age.seconds_left(jwt(iat=NOW - 100, exp=NOW + 3000), now=NOW) == 800     # 15 min rule wins
    assert token_age.seconds_left(jwt(iat=NOW - 100, exp=NOW + 30), now=NOW) == 30         # exp wins
    assert token_age.seconds_left(jwt(iat=NOW - 5000, exp=NOW - 10), now=NOW) == 0         # never negative
    assert token_age.seconds_left("not-a-jwt", now=NOW) is None


class FakeHttpResponse:
    def __init__(self, status=200, body=None, raises=False):
        self.status_code, self._body, self._raises = status, body, raises
        self.is_success = 200 <= status < 300

    def json(self):
        if self._raises:
            raise ValueError("no json")
        return self._body


@pytest.fixture
def provider(monkeypatch):
    """Fake Supabase Auth: counts calls and answers whatever `answer` says."""
    monkeypatch.setenv("SUPABASE_URL", "https://project.example.test")
    monkeypatch.setenv("SUPABASE_KEY", "anon-key-for-tests")

    class Provider:
        calls = 0
        answer = FakeHttpResponse(200, {"id": UID})

    def fake_get(url, headers, timeout):
        Provider.calls += 1
        if isinstance(Provider.answer, Exception):
            raise Provider.answer
        return Provider.answer
    monkeypatch.setattr(identity_repository.http_client, "get", fake_get)
    return Provider


def fresh_token(**extra):
    import time
    return jwt(iat=int(time.time()) - 10, exp=int(time.time()) + 3000, **extra)


def test_an_expired_token_is_rejected_without_asking_the_provider(provider):
    import time
    old = jwt(iat=int(time.time()) - 3600, exp=int(time.time()) + 3600)  # provider would still say yes
    with pytest.raises(InvalidSession):
        SupabaseIdentityRepository().current_user(old)
    assert provider.calls == 0


def test_provider_401_and_403_mean_invalid_session(provider):
    for status in (401, 403):
        provider.answer = FakeHttpResponse(status)
        with pytest.raises(InvalidSession):
            SupabaseIdentityRepository().current_user(fresh_token(n=status))


def test_provider_problems_mean_unavailable_not_valid(provider):
    token = fresh_token()
    for answer in (FakeHttpResponse(500), FakeHttpResponse(200, raises=True), FakeHttpResponse(200, {"id": ""}),
                   FakeHttpResponse(200, ["x"]), httpx.ConnectError("down")):
        provider.answer = answer
        with pytest.raises(IdentityUnavailable):
            SupabaseIdentityRepository().current_user(token)
    assert len(session_cache) == 0  # nothing wrong was remembered


def test_a_protected_endpoint_answers_401_for_a_missing_malformed_and_expired_token(provider):
    import time
    old = jwt(iat=int(time.time()) - 3600, exp=int(time.time()) + 3600)
    assert client.get("/api/core/profile").status_code == 401
    assert client.get("/api/core/profile", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/api/core/profile", headers={"Authorization": f"Bearer {old}"}).status_code == 401
    provider.answer = FakeHttpResponse(401)
    response = client.get("/api/core/profile", headers={"Authorization": f"Bearer {fresh_token()}"})
    assert response.status_code == 401
    assert "supabase" not in response.text.lower() and "jwt" not in response.text.lower()  # no provider text leaks


class FakeAuthRepository:
    def __init__(self, expires_in):
        self.expires_in = expires_in

    def authenticate_with_lockout(self, username, password, max_failures):
        return {"access_token": "token", "token_type": "bearer", "expires_in": self.expires_in,
                "user": {"id": UID, "username": username, "role": "student"}}


@pytest.mark.parametrize("from_provider, expected", [(3600, 900), (900, 900), (600, 600)])
def test_the_session_told_to_the_browser_never_exceeds_15_minutes(from_provider, expected):
    app.dependency_overrides[get_auth_repository] = lambda: FakeAuthRepository(from_provider)
    try:
        response = client.post("/api/core/auth/login", json={"username": "a@b.c", "password": "pw"})
    finally:
        app.dependency_overrides.pop(get_auth_repository, None)
    assert response.status_code == 200 and response.json()["expires_in"] == expected


# ------------------------------------------------------------------ #258: the cache

class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def test_cache_miss_then_hit_then_expiry():
    clock = Clock()
    cache = SessionCache(clock=clock)
    assert cache.get("t") is None                                  # miss
    cache.set("t", {"id": UID})
    assert cache.get("t") == {"id": UID}                           # hit
    clock.now += 29
    assert cache.get("t") == {"id": UID}                           # still inside the 30 s TTL
    clock.now += 2
    assert cache.get("t") is None and len(cache) == 0              # expired entry is gone


def test_cache_never_outlives_the_token(monkeypatch):
    clock = Clock()
    cache = SessionCache(clock=clock)
    cache.set("short", {"id": UID}, token_seconds_left=5)
    cache.set("dead", {"id": UID}, token_seconds_left=0)
    assert cache.get("dead") is None                               # an expired token is not stored at all
    clock.now += 6
    assert cache.get("short") is None                              # gone when the token is gone


def test_cache_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("SESSION_CACHE_TTL_SECONDS", "0")
    cache = SessionCache(clock=Clock())
    cache.set("t", {"id": UID})
    assert cache.get("t") is None


def test_cache_keeps_a_hash_not_the_raw_token():
    cache = SessionCache(clock=Clock())
    cache.set("super-secret-token", {"id": UID})
    assert "super-secret-token" not in repr(cache._entries)


def test_cache_returns_copies_so_a_caller_cannot_change_what_is_stored():
    cache = SessionCache(clock=Clock())
    cache.set("t", {"id": UID})
    cache.get("t")["id"] = "someone-else"
    assert cache.get("t") == {"id": UID}


def test_cache_invalidate_and_clear():
    cache = SessionCache(clock=Clock())
    cache.set("a", {"id": "1"})
    cache.set("b", {"id": "2"})
    cache.invalidate("a")
    assert cache.get("a") is None and cache.get("b") == {"id": "2"}
    cache.invalidate("never-stored")                               # harmless
    cache.clear()
    assert len(cache) == 0


def test_cache_is_bounded_and_drops_the_oldest(monkeypatch):
    monkeypatch.setenv("SESSION_CACHE_MAX_ENTRIES", "3")
    cache = SessionCache(clock=Clock())
    for n in range(5):
        cache.set(f"t{n}", {"id": str(n)})
    assert len(cache) == 3
    assert cache.get("t0") is None and cache.get("t1") is None and cache.get("t4") == {"id": "4"}


def test_second_request_with_the_same_token_does_not_call_the_provider_again(provider):
    token = fresh_token()
    repo = SupabaseIdentityRepository()
    assert repo.current_user(token) == {"id": UID}
    assert repo.current_user(token) == {"id": UID}
    assert provider.calls == 1                                      # cache hit


def test_a_different_token_is_a_miss(provider):
    repo = SupabaseIdentityRepository()
    repo.current_user(fresh_token(n=1))
    repo.current_user(fresh_token(n=2))
    assert provider.calls == 2


def test_a_rejected_token_is_asked_again_every_time_and_never_cached(provider):
    provider.answer = FakeHttpResponse(401)
    token = fresh_token()
    for _ in range(3):
        with pytest.raises(InvalidSession):
            SupabaseIdentityRepository().current_user(token)
    assert provider.calls == 3 and len(session_cache) == 0


def test_a_cached_yes_is_dropped_when_the_provider_later_says_no(provider):
    token = fresh_token()
    repo = SupabaseIdentityRepository()
    repo.current_user(token)
    session_cache.invalidate(token)                                 # e.g. sign-out
    provider.answer = FakeHttpResponse(401)
    with pytest.raises(InvalidSession):
        repo.current_user(token)


def test_a_cached_entry_cannot_outlive_the_15_minute_rule(provider, monkeypatch):
    import time
    token = jwt(iat=int(time.time()) - 880, exp=int(time.time()) + 3000)  # 20 s of life left under the 15 min rule
    repo = SupabaseIdentityRepository()
    repo.current_user(token)
    ttl_left = max(expires_at - time.monotonic() for expires_at, _ in session_cache._entries.values())
    assert 0 < ttl_left <= 21


def test_the_shared_client_is_reused_between_calls(monkeypatch):
    from app.data import http_client
    seen = []

    def answer(request):
        seen.append((str(request.url), request.headers["apikey"]))
        return httpx.Response(200, json={"id": UID})
    built = []
    real_client = httpx.Client

    def build(**kwargs):
        built.append(kwargs)
        return real_client(transport=httpx.MockTransport(answer))
    monkeypatch.setattr(http_client, "_client", None)
    monkeypatch.setattr(http_client.httpx, "Client", build)
    for _ in range(3):
        assert http_client.get("https://project.example.test/x", headers={"apikey": "k"}, timeout=5).status_code == 200
    assert len(built) == 1 and seen == [("https://project.example.test/x", "k")] * 3

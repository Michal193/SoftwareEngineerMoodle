"""AB#217 / AB#219: password reset. Fake Supabase only."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.password_reset_routes import get_reset_repository
from app.data.password_reset_repository import SupabasePasswordResetRepository
from app.main import app
from app.services import password_reset

client = TestClient(app)


class FakeRepo:
    def __init__(self, error=None):
        self.calls, self.error = [], error

    def send_recovery(self, email):
        self.calls.append(("recover", email))
        if self.error:
            raise self.error

    def update_password(self, token, password):
        self.calls.append(("update", token, password))
        if self.error:
            raise self.error


@pytest.fixture
def repo():
    holder = {"repo": FakeRepo()}
    app.dependency_overrides[get_reset_repository] = lambda: holder["repo"]
    yield holder
    app.dependency_overrides.pop(get_reset_repository, None)


def test_request_reset_same_answer_and_normalized_email(repo):
    response = client.post("/api/core/auth/password-reset", json={"email": " Noa@Example.TEST "})
    assert response.status_code == 202
    assert "אם הכתובת רשומה" in response.json()["message"]
    assert repo["repo"].calls == [("recover", "noa@example.test")]
    assert response.headers["cache-control"] == "no-store"


def test_request_reset_rejects_bad_email(repo):
    assert client.post("/api/core/auth/password-reset", json={"email": "nope"}).status_code == 422
    assert repo["repo"].calls == []


def test_request_reset_rate_limited(repo):
    repo["repo"] = FakeRepo(password_reset.TooManyRequests())
    assert client.post("/api/core/auth/password-reset", json={"email": "a@b.co"}).status_code == 429


def test_complete_requires_link_token(repo):
    response = client.post("/api/core/auth/password-reset/complete", json={"password": "abcd1234"})
    assert response.status_code == 401
    assert repo["repo"].calls == []


@pytest.mark.parametrize("password", ["short1", "onlyletters", "12345678"])
def test_complete_enforces_password_policy(repo, password):
    response = client.post("/api/core/auth/password-reset/complete", json={"password": password},
                           headers={"Authorization": "Bearer link-token"})
    assert response.status_code == 422
    assert password not in response.text
    assert repo["repo"].calls == []


def test_complete_updates_password(repo):
    response = client.post("/api/core/auth/password-reset/complete", json={"password": "newpass123"},
                           headers={"Authorization": "Bearer link-token"})
    assert response.status_code == 200
    assert repo["repo"].calls == [("update", "link-token", "newpass123")]


def test_used_or_expired_link(repo):
    repo["repo"] = FakeRepo(password_reset.InvalidResetLink())
    response = client.post("/api/core/auth/password-reset/complete", json={"password": "newpass123"},
                           headers={"Authorization": "Bearer used-token"})
    assert response.status_code == 401
    assert "כבר נוצל" in response.json()["detail"]


def test_repository_maps_supabase_answers(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test-anon-key")
    answers = {}

    def fake(method):
        def call(url, **kwargs):
            return httpx.Response(answers[method], json=answers.get(method + "_json", {}),
                                  request=httpx.Request(method.upper(), url))
        return call
    monkeypatch.setattr(httpx, "post", fake("post"))
    monkeypatch.setattr(httpx, "put", fake("put"))
    repo = SupabasePasswordResetRepository("http://localhost:3000/")

    answers["post"] = 200
    repo.send_recovery("a@b.co")
    answers["post"] = 404           # unknown email must look the same
    repo.send_recovery("a@b.co")
    answers["post"] = 429
    with pytest.raises(password_reset.TooManyRequests):
        repo.send_recovery("a@b.co")

    answers["put"] = 401
    with pytest.raises(password_reset.InvalidResetLink):
        repo.update_password("t", "newpass123")
    answers.update(put=422, put_json={"error_code": "same_password"})
    with pytest.raises(password_reset.PasswordRejected, match="שונה"):
        repo.update_password("t", "newpass123")
    answers.update(put=200, put_json={})
    repo.update_password("t", "newpass123")

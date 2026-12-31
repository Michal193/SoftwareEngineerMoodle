"""Exercise the login routes with real OTP logic and synthetic provider sessions."""
import base64
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.auth_routes import get_auth_repository
from app.api.two_factor_routes import get_two_factor_factory
from app.main import app
from app.services.email_otp import EmailOTP
from app.services.two_factor_service import TwoFactorService
from tests.test_email_otp import Store

AUTH = "/api/core/auth"
USER_ID, SESSION_ID = str(uuid4()), str(uuid4())
EMAIL = "student@example.invalid"


@pytest.fixture
def login_flow(monkeypatch):
    class LoginStore(Store):
        class Tx(Store.Tx):
            profile = {"role": "student", "is_2fa_enabled": True}

    store = LoginStore()
    store.profiles = {USER_ID: (EMAIL, True)}
    clock = [datetime.now(timezone.utc)]
    mailer = Mock()
    codes = iter(["013579", "123456"])
    otp = EmailOTP(store, mailer, b"x" * 32, clock=lambda: clock[0], code_factory=lambda: next(codes))
    expiry = int(clock[0].timestamp()) + 900
    claims = {"sub": USER_ID, "session_id": SESSION_ID, "exp": expiry}
    encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    token = f"fixture.{encoded}.signature"
    sessions = Mock()
    sessions.pending_token.return_value = token
    identity = Mock()
    identity.current_user.return_value = {"id": USER_ID}
    service = TwoFactorService(otp, sessions, identity)
    repository = Mock()
    repository.authenticate_with_lockout.return_value = {
        "requires_2fa": True, "access_token": token, "user": {"id": USER_ID},
    }
    monkeypatch.setitem(app.dependency_overrides, get_auth_repository, lambda: repository)
    monkeypatch.setitem(app.dependency_overrides, get_two_factor_factory, lambda: lambda: service)
    with TestClient(app) as client:
        response = client.post(f"{AUTH}/login", json={"username": EMAIL, "password": "synthetic"})
        assert response.status_code == 200
        assert response.json()["status"] == "PENDING_2FA"
        assert token not in response.text
        mailer.send.assert_called_once_with(EMAIL, "013579")
        yield client, {"challenge_id": response.json()["challenge_id"]}, clock, token, sessions, identity


def test_resend_rotates_code_and_success_releases_token_once(login_flow):
    client, challenge, clock, token, sessions, _ = login_flow
    resend = f"{AUTH}/2fa/login/resend"
    verify = f"{AUTH}/2fa/login/verify"
    assert client.post(resend, json=challenge).status_code == 429
    clock[0] += timedelta(seconds=30)
    assert client.post(resend, json=challenge).status_code == 200
    assert client.post(verify, json=challenge | {"code": "013579"}).status_code == 400
    response = client.post(verify, json=challenge | {"code": "123456"})
    assert response.status_code == 200
    assert response.json()["access_token"] == token
    assert client.post(verify, json=challenge | {"code": "123456"}).status_code == 400
    sessions.mark_verified.assert_called_once()


def test_wrong_provider_identity_cannot_receive_the_pending_session(login_flow):
    client, challenge, _, token, sessions, identity = login_flow
    identity.current_user.return_value = {"id": str(uuid4())}
    response = client.post(f"{AUTH}/2fa/login/verify", json=challenge | {"code": "013579"})
    assert response.status_code == 503
    assert token not in response.text
    sessions.mark_verified.assert_not_called()

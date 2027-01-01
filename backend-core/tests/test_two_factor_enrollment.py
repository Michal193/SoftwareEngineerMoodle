"""Profile enrollment through its public endpoints with a simulated email provider."""
import base64
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.api.profile_routes import get_identity_repository
from app.api.two_factor_routes import get_two_factor_factory
from app.data.two_factor_sessions import create_two_factor_service
from app.main import app
from app.services.auth_service import AuthenticationUnavailable
from app.services.email_otp import EmailOTP
from app.services.two_factor_service import TwoFactorService
from tests.test_email_otp import Store

BASE = "/api/core/auth/2fa"
USER, PEER = str(uuid4()), str(uuid4())
EMAIL = "profile@example.invalid"


@pytest.fixture
def enrollment(monkeypatch):
    settings = {USER: False, PEER: False}
    clock = [datetime.now(timezone.utc)]

    class EnrollmentStore(Store):
        class Tx(Store.Tx):
            @property
            def profile(self):
                return {"is_2fa_enabled": settings[self.key[0]]}

    store = EnrollmentStore()
    store.profiles = {USER: (EMAIL, True), PEER: ("peer@example.invalid", True)}
    mailer = Mock()
    otp = EmailOTP(store, mailer, b"x" * 32, clock=lambda: clock[0], code_factory=lambda: "013579")
    tokens = {}
    for user in settings:
        claims = {"sub": user, "session_id": str(uuid4()), "exp": int(clock[0].timestamp()) + 900}
        encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        tokens[user] = f"fixture.{encoded}.signature"
    identity = Mock()
    identities_by_token = {token: {"id": user} for user, token in tokens.items()}
    identity.current_user.side_effect = identities_by_token.__getitem__
    sessions = Mock()
    sessions.set_enabled.side_effect = lambda tx, user, value: settings.update({user: value})
    sessions.is_verified.return_value = True
    service = TwoFactorService(otp, sessions, identity)
    monkeypatch.setitem(app.dependency_overrides, get_identity_repository, lambda: identity)
    monkeypatch.setitem(app.dependency_overrides, get_two_factor_factory, lambda: lambda: service)
    with TestClient(app) as client:
        yield client, {user: {"Authorization": f"Bearer {token}"} for user, token in tokens.items()}, clock, mailer, settings


def test_enrollment_requires_own_valid_code_then_can_be_disabled(enrollment):
    client, headers, _, mailer, settings = enrollment
    assert client.post(f"{BASE}/enrollment/start").status_code == 401
    response = client.post(f"{BASE}/enrollment/start", headers=headers[USER])
    assert response.status_code == 200
    mailer.send.assert_called_once_with(EMAIL, "013579")
    challenge = {"challenge_id": response.json()["challenge_id"]}
    verify = f"{BASE}/enrollment/verify"
    assert client.post(verify, headers=headers[PEER], json=challenge | {"code": "013579"}).status_code == 403
    assert client.post(verify, headers=headers[USER], json=challenge | {"code": "999999"}).status_code == 400
    assert client.get(f"{BASE}/settings", headers=headers[USER]).json() == {"is_2fa_enabled": False}
    assert client.post(verify, headers=headers[USER], json=challenge | {"code": "013579"}).json() == {
        "is_2fa_enabled": True,
    }
    assert settings == {USER: True, PEER: False}
    assert client.delete(f"{BASE}/settings", headers=headers[USER]).json() == {"is_2fa_enabled": False}


def test_expired_enrollment_cannot_enable_profile(enrollment):
    client, headers, clock, _, settings = enrollment
    response = client.post(f"{BASE}/enrollment/start", headers=headers[USER])
    clock[0] += timedelta(minutes=5)
    expired = client.post(f"{BASE}/enrollment/verify", headers=headers[USER], json={
        "challenge_id": response.json()["challenge_id"], "code": "013579",
    })
    assert expired.status_code == 410
    assert settings[USER] is False


def test_enrollment_is_disabled_until_login_verification_is_available(monkeypatch):
    monkeypatch.setenv("CORE_EMAIL_2FA_ENABLED", "true")
    monkeypatch.delattr(TwoFactorService, "verify_login", raising=False)
    with pytest.raises(AuthenticationUnavailable):
        create_two_factor_service()

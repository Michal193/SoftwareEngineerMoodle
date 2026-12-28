"""Core email 2FA workflow. An actual provider session is released only after OTP."""
import base64
import json
import time
from uuid import UUID

from app.services.auth_service import AuthenticationUnavailable
from app.services.email_otp import OTPError

ROLES = {'student', 'lecturer', 'teaching_assistant', 'admin'}


def session_claims(token, user_id):
    """Decode claims ONLY from a provider-issued or provider-validated token."""
    try:
        parts = token.split('.')
        if len(parts) != 3:
            raise ValueError()
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + '=' * (-len(parts[1]) % 4)))
        if str(UUID(claims['sub'])) != str(UUID(user_id)):
            raise ValueError()
        session_id = str(UUID(claims['session_id']))
        expiry = claims['exp']
        if type(expiry) is not int or expiry <= time.time():
            raise ValueError()
        return session_id, expiry
    except (ValueError, KeyError, TypeError, AttributeError):
        raise AuthenticationUnavailable() from None


class TwoFactorService:
    def __init__(self, otp, sessions, identity):
        self.otp, self.sessions, self.identity = otp, sessions, identity

    def start_login(self, session):
        token, user_id = session['access_token'], session['user']['id']
        sid, expiry = session_claims(token, user_id)
        def before(tx):
            self.sessions.require_rollout(tx)
            if tx.profile['is_2fa_enabled'] is not True:
                raise AuthenticationUnavailable()
        def persist(tx, challenge):
            self.sessions.save_pending(tx, challenge, token, expiry)
        return self.otp.start(user_id=user_id, purpose='login', binding=sid,
                              before_create=before, on_created=persist)

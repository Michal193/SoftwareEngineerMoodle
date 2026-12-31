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

    def verify_login(self, challenge_id, code):
        def finish(tx, challenge):
            self.sessions.require_rollout(tx)
            if tx.profile['is_2fa_enabled'] is not True or tx.profile['role'] not in ROLES:
                raise AuthenticationUnavailable()
            token = self.sessions.pending_token(tx, challenge)
            try:
                identity = self.identity.current_user(token)
            except Exception:
                raise AuthenticationUnavailable() from None
            if identity['id'] != challenge.user_id:
                raise AuthenticationUnavailable()
            sid, expiry = session_claims(token, challenge.user_id)
            # This binding was created from the first-factor session id.
            if not self.otp.matches_binding(challenge, sid):
                raise AuthenticationUnavailable()
            self.sessions.mark_verified(tx, challenge.user_id, sid, expiry)
            self.sessions.delete_pending(tx, challenge.user_id)
            return {'access_token': token, 'token_type': 'bearer', 'expires_in': int(expiry-time.time()),
                    'user': {'id': challenge.user_id, 'username': tx.email, 'role': tx.profile['role']}}
        return self.otp.verify(challenge_id, code, purpose='login', on_verified=finish)

    def resend_login(self, challenge_id):
        return self.otp.resend(challenge_id, purpose='login')

    def start_enrollment(self, identity):
        sid, _ = session_claims(identity.token, identity.user_id)
        def before(tx):
            self.sessions.require_rollout(tx)
            if tx.profile['is_2fa_enabled'] is True:
                raise OTPError('OTP_INVALID')
        return self.otp.start(user_id=identity.user_id, purpose='enrollment', binding=sid,
                              before_create=before)

    def verify_enrollment(self, identity, challenge_id, code):
        sid, expiry = session_claims(identity.token, identity.user_id)
        def finish(tx, challenge):
            self.sessions.require_rollout(tx)
            if tx.profile['is_2fa_enabled'] is True:
                raise OTPError('OTP_INVALID')
            self.sessions.set_enabled(tx, challenge.user_id, True)
            self.sessions.mark_verified(tx, challenge.user_id, sid, expiry)
            return {'is_2fa_enabled': True}
        return self.otp.verify(challenge_id, code, purpose='enrollment', expected_user_id=identity.user_id,
                               binding=sid, on_verified=finish)

    def resend_enrollment(self, identity, challenge_id):
        sid, _ = session_claims(identity.token, identity.user_id)
        return self.otp.resend(challenge_id, purpose='enrollment', expected_user_id=identity.user_id, binding=sid)

    def disable(self, identity):
        sid, _ = session_claims(identity.token, identity.user_id)
        with self.otp.store.for_account(identity.user_id, 'enrollment') as tx:
            self.sessions.require_rollout(tx)
            if not tx.active:
                raise OTPError('ACCOUNT_INACTIVE')
            if tx.profile['is_2fa_enabled'] is True:
                if not self.sessions.is_verified(tx, identity.user_id, sid):
                    raise OTPError('OTP_REQUIRED')
                self.sessions.set_enabled(tx, identity.user_id, False)
                self.sessions.revoke(tx, identity.user_id)
        return {'is_2fa_enabled': False}

    def status(self, identity):
        sid, _ = session_claims(identity.token, identity.user_id)
        with self.otp.store.for_account(identity.user_id, 'enrollment') as tx:
            self.sessions.require_rollout(tx)
            if not tx.active:
                raise OTPError('ACCOUNT_INACTIVE')
            enabled = tx.profile['is_2fa_enabled'] is True
            if enabled and not self.sessions.is_verified(tx, identity.user_id, sid):
                raise OTPError('OTP_REQUIRED')
            return enabled

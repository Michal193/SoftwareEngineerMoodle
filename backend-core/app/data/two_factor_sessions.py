"""Protected flow persistence. All mutating operations use the OTP row transaction."""
import os
from pathlib import Path
from app.data.login_store import login_connection
from app.data.email_otp_store import PostgresOTPStore
from app.data.email_otp_mailer import SMTPMailer
from app.services.auth_service import AuthenticationUnavailable
from app.services.email_otp import EmailOTP
from app.services.two_factor_service import TwoFactorService


class PostgresTwoFactorSessions:
    def require_rollout(self, tx):
        row = tx.connection.execute('select enabled from public.core_email_2fa_rollout where singleton for share').fetchone()
        if not row or row['enabled'] is not True:
            raise AuthenticationUnavailable()

    def set_enabled(self, tx, user_id, enabled):
        tx.connection.execute('update public.profiles set is_2fa_enabled=%s where id=%s', (enabled, user_id))

    def mark_verified(self, tx, user_id, sid, expiry):
        tx.connection.execute("""insert into public.core_verified_email_sessions(user_id,session_id,expires_at)
            values (%s,%s,to_timestamp(%s)) on conflict(user_id,session_id)
            do update set expires_at=excluded.expires_at""", (user_id, sid, expiry))

    def is_verified(self, tx, user_id, sid):
        return bool(tx.connection.execute("""select 1 from public.core_verified_email_sessions
          where user_id=%s and session_id=%s and expires_at>now()""", (user_id, sid)).fetchone())

    def revoke(self, tx, user_id):
        for table in ('core_verified_email_sessions', 'core_pending_email_sessions', 'email_otp_challenges'):
            tx.connection.execute(f'delete from public.{table} where user_id=%s', (user_id,))


def rollout_requested():
    return os.getenv('CORE_EMAIL_2FA_ENABLED') == 'true'


def create_two_factor_service():
    # Two independent switches: application config AND database rollout marker.
    # An enrolled account must be able to complete its next login.
    if not rollout_requested() or not hasattr(TwoFactorService, 'verify_login'):
        raise AuthenticationUnavailable()
    try:
        with login_connection() as connection:
            row = connection.execute('select enabled from public.core_email_2fa_rollout where singleton').fetchone()
            if not row or row['enabled'] is not True:
                raise AuthenticationUnavailable()
        pepper = Path(os.environ['CORE_OTP_PEPPER_FILE']).read_bytes().rstrip(b'\r\n')
        return TwoFactorService(EmailOTP(PostgresOTPStore(), SMTPMailer(), pepper),
                                PostgresTwoFactorSessions())
    except (OSError, KeyError, ValueError):
        raise AuthenticationUnavailable() from None

"""Serialize each challenge across workers via the existing trusted DB connection."""
from contextlib import contextmanager
from dataclasses import asdict
from app.data.login_store import login_connection
from app.services.email_otp import Challenge, OTPError


class _Transaction:
    def __init__(self, connection, profile=None, challenge=None):
        self.connection = connection
        self.profile = profile
        self.active = bool(profile and profile['status'] == 'active')
        self.email = profile['email'] if profile else None
        self.challenge = Challenge(**{**challenge, 'user_id': str(challenge['user_id'])}) if challenge else None

    def save(self, challenge):
        self.connection.execute('''insert into public.email_otp_challenges
            (user_id, purpose, email, challenge_hash, binding_hash, code_hash, expires_at, sent_at, attempts, consumed)
            values (%(user_id)s, %(purpose)s, %(email)s, %(challenge_hash)s, %(binding_hash)s, %(code_hash)s,
                    %(expires_at)s, %(sent_at)s, %(attempts)s, %(consumed)s)
            on conflict (user_id, purpose) do update set email=excluded.email,
            challenge_hash=excluded.challenge_hash, binding_hash=excluded.binding_hash,
            code_hash=excluded.code_hash, expires_at=excluded.expires_at, sent_at=excluded.sent_at,
            attempts=excluded.attempts, consumed=excluded.consumed''', asdict(challenge))
        self.challenge = challenge


class PostgresOTPStore:
    @staticmethod
    def _lock(connection, user_id, purpose):
        # Same lock order for start/verify/resend, preventing race conditions.
        profile = connection.execute('select email,status,role,is_2fa_enabled from public.profiles where id=%s for update',
                                     (user_id,)).fetchone()
        record = connection.execute('select * from public.email_otp_challenges where user_id=%s and purpose=%s for update',
                                    (user_id, purpose)).fetchone()
        return _Transaction(connection, profile, record)

    @contextmanager
    def for_account(self, user_id, purpose):
        with login_connection() as connection:
            # Domain errors must be raised outside login_connection, whose adapter
            # intentionally maps unexpected exceptions to AuthenticationUnavailable.
            error = None
            try:
                yield self._lock(connection, user_id, purpose)
            except OTPError as exc:
                error = exc
        if error:
            raise error

    @contextmanager
    def for_challenge(self, digest):
        with login_connection() as connection:
            ref = connection.execute('select user_id,purpose from public.email_otp_challenges where challenge_hash=%s',
                                     (digest,)).fetchone()
            tx = self._lock(connection, ref['user_id'], ref['purpose']) if ref else _Transaction(connection)
            if tx.challenge and tx.challenge.challenge_hash != digest:
                tx.challenge = None  # replaced between lookup and row lock
            error = None
            try:
                yield tx
            except OTPError as exc:
                error = exc
        if error:
            raise error

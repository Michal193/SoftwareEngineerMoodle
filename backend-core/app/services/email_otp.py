"""Email OTP challenge lifecycle for enrollment and login (AB#244/243/252).

This service does not grant access or enable a profile. Callers must bind an
OTP to a verified first-factor session and enforce that assurance everywhere.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import hmac
import hashlib
import secrets
from typing import Literal

Purpose = Literal['enrollment', 'login']
LIFETIME = timedelta(minutes=5)
COOLDOWN = timedelta(seconds=30)
MAX_ATTEMPTS = 5


class OTPError(Exception):
    def __init__(self, code, retry_after_seconds=None):
        super().__init__(code)
        self.code = code
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class Challenge:
    user_id: str
    purpose: Purpose
    email: str
    challenge_hash: str
    binding_hash: str
    code_hash: str
    expires_at: datetime
    sent_at: datetime
    attempts: int = 0
    consumed: bool = False


class EmailOTP:
    def __init__(self, store, mailer, pepper: bytes, *, clock=None, code_factory=None):
        if not isinstance(pepper, bytes) or len(pepper) < 32:
            raise ValueError('OTP pepper must contain at least 32 bytes')
        self.store, self.mailer, self.pepper = store, mailer, pepper
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.code_factory = code_factory or (lambda: f'{secrets.randbelow(1_000_000):06d}')

    def _hash(self, label, value):
        return hmac.new(self.pepper, (label + '\0' + value).encode(), hashlib.sha256).hexdigest()

    def matches_binding(self, challenge, binding):
        return hmac.compare_digest(challenge.binding_hash, self._hash('binding', binding))

    def _code_hash(self, challenge_hash, code):
        return self._hash('code', challenge_hash + '\0' + code)

    @staticmethod
    def _pending(challenge_id):
        return {'status': 'PENDING_2FA', 'challenge_id': challenge_id,
                'retry_after_seconds': int(COOLDOWN.total_seconds())}

    def start(self, *, user_id, purpose: Purpose, binding: str, before_create=None, on_created=None):
        if purpose not in ('login', 'enrollment') or not binding:
            raise ValueError('A valid purpose and first-factor session binding are required')
        challenge_id = secrets.token_urlsafe(32)
        digest = self._hash('challenge', challenge_id)
        with self.store.for_account(user_id, purpose) as tx:
            now = self.clock()
            if not tx.active:
                raise OTPError('ACCOUNT_INACTIVE')
            if before_create is not None:
                before_create(tx)
            previous = tx.challenge
            # Starting again must not reset the attempt limit or bypass resend cooldown.
            if previous and now < (previous.sent_at + COOLDOWN if previous.consumed else previous.expires_at):
                available_at = previous.sent_at + COOLDOWN if previous.consumed else previous.expires_at
                wait = max(1, int((available_at - now).total_seconds() + 0.999))
                raise OTPError('OTP_COOLDOWN', wait)
            code = self.code_factory()
            challenge = Challenge(user_id, purpose, tx.email, digest, self._hash('binding', binding),
                                  self._code_hash(digest, code), now + LIFETIME, now)
            self.mailer.send(tx.email, code)
            tx.save(challenge)
            if on_created is not None:
                on_created(tx, challenge)
        return self._pending(challenge_id)

    def _validate(self, tx, purpose, now, expected_user_id, binding):
        current = tx.challenge
        if not current or current.purpose != purpose:
            return OTPError('OTP_INVALID')
        if purpose == 'enrollment' and (not expected_user_id or not binding):
            return OTPError('OTP_INVALID')
        if expected_user_id is not None and current.user_id != expected_user_id:
            return OTPError('OTP_FORBIDDEN')
        if binding is not None and not hmac.compare_digest(current.binding_hash, self._hash('binding', binding)):
            return OTPError('OTP_INVALID')
        if not tx.active or tx.email != current.email:
            return OTPError('ACCOUNT_INACTIVE')
        if current.consumed:
            return OTPError('OTP_INVALID')
        if now >= current.expires_at:
            return OTPError('OTP_EXPIRED')
        if current.attempts >= MAX_ATTEMPTS:
            return OTPError('OTP_TOO_MANY_ATTEMPTS')
        return None

    def verify(self, challenge_id, code, *, purpose: Purpose, expected_user_id=None, binding=None, on_verified=None):
        digest = self._hash('challenge', challenge_id)
        error = None
        result = None
        with self.store.for_challenge(digest) as tx:
            error = self._validate(tx, purpose, self.clock(), expected_user_id, binding)
            if not error:
                current = tx.challenge
                actual = self._code_hash(digest, code)
                if not hmac.compare_digest(current.code_hash, actual):
                    attempts = current.attempts + 1
                    tx.save(replace(current, attempts=attempts))
                    error = OTPError('OTP_TOO_MANY_ATTEMPTS' if attempts >= MAX_ATTEMPTS else 'OTP_INVALID')
                else:
                    result = on_verified(tx, current) if on_verified is not None else current
                    tx.save(replace(current, consumed=True))
        # Failures must commit their increment before returning an error.
        if error:
            raise error
        return result

    def resend(self, challenge_id, *, purpose: Purpose, expected_user_id=None, binding=None):
        digest = self._hash('challenge', challenge_id)
        with self.store.for_challenge(digest) as tx:
            now = self.clock()
            error = self._validate(tx, purpose, now, expected_user_id, binding)
            if error:
                raise error
            current = tx.challenge
            if now < current.sent_at + COOLDOWN:
                wait = max(1, int((current.sent_at + COOLDOWN - now).total_seconds() + 0.999))
                raise OTPError('OTP_COOLDOWN', wait)
            code = self.code_factory()
            # Do not accidentally reuse the previous six-digit value.
            for _ in range(10):
                if not hmac.compare_digest(current.code_hash, self._code_hash(digest, code)):
                    break
                code = self.code_factory()
            else:
                raise OTPError('OTP_UNAVAILABLE')
            self.mailer.send(tx.email, code)
            tx.save(replace(current, code_hash=self._code_hash(digest, code), sent_at=now))
        return self._pending(challenge_id)

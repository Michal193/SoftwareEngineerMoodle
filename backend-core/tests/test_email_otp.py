from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
import pytest
from app.services.email_otp import EmailOTP, OTPError
from app.data.email_otp_mailer import SMTPMailer, MailUnavailable


class Store:
    def __init__(self):
        self.records = {}
        self.profiles = {'u1': ('test@example.invalid', True), 'u2': ('other@example.invalid', True)}
        self.lock = Lock()

    class Tx:
        def __init__(self, store, key):
            self.store, self.key = store, key
            self.email, self.active = store.profiles.get(key[0], (None, False))
            self.challenge = store.records.get(key)
        def save(self, record):
            self.store.records[self.key] = record
            self.challenge = record

    @contextmanager
    def for_account(self, user_id, purpose):
        with self.lock:
            yield self.Tx(self, (user_id, purpose))

    @contextmanager
    def for_challenge(self, digest):
        with self.lock:
            key = next((key for key, value in self.records.items() if value.challenge_hash == digest), (None, None))
            yield self.Tx(self, key)


@pytest.fixture
def setup():
    clock = [datetime(2026, 12, 28, tzinfo=timezone.utc)]
    store = Store()
    mailer = Mock()
    codes = iter(['012345', '654321', '111111', '222222'])
    otp = EmailOTP(store, mailer, b'x' * 32, clock=lambda: clock[0], code_factory=lambda: next(codes))
    return otp, store, mailer, clock


def start(otp, purpose='login'):
    return otp.start(user_id='u1', purpose=purpose, binding='trusted-session')['challenge_id']


def fails(code, fn):
    with pytest.raises(OTPError) as failure:
        fn()
    assert failure.value.code == code
    return failure.value


def test_start_and_consume(setup):
    otp, store, mailer, _ = setup
    challenge = start(otp)
    mailer.send.assert_called_once_with('test@example.invalid', '012345')
    record = store.records['u1', 'login']
    assert challenge not in repr(record) and '012345' not in repr(record)
    assert record.binding_hash != 'trusted-session'
    assert otp.verify(challenge, '012345', purpose='login').user_id == 'u1'
    assert store.records['u1', 'login'].consumed
    fails('OTP_INVALID', lambda: otp.verify(challenge, '012345', purpose='login'))


def test_attempt_limit_and_resend_preserves_failures(setup):
    otp, store, mailer, clock = setup
    challenge = start(otp)
    for _ in range(3):
        fails('OTP_INVALID', lambda: otp.verify(challenge, '999999', purpose='login'))
    clock[0] += timedelta(seconds=30)
    otp.resend(challenge, purpose='login')
    mailer.send.assert_called_with('test@example.invalid', '654321')
    assert store.records['u1', 'login'].attempts == 3
    fails('OTP_INVALID', lambda: otp.verify(challenge, '012345', purpose='login'))
    fails('OTP_TOO_MANY_ATTEMPTS', lambda: otp.verify(challenge, '999999', purpose='login'))
    fails('OTP_TOO_MANY_ATTEMPTS', lambda: otp.verify(challenge, '654321', purpose='login'))
    fails('OTP_TOO_MANY_ATTEMPTS', lambda: otp.resend(challenge, purpose='login'))
    fails('OTP_COOLDOWN', lambda: start(otp))


def test_expiry_boundary_and_cooldown(setup):
    otp, _, mailer, clock = setup
    challenge = start(otp)
    assert fails('OTP_COOLDOWN', lambda: otp.resend(challenge, purpose='login')).retry_after_seconds == 30
    clock[0] += timedelta(seconds=299)
    otp.resend(challenge, purpose='login')
    clock[0] += timedelta(seconds=1)
    fails('OTP_EXPIRED', lambda: otp.verify(challenge, '654321', purpose='login'))
    fails('OTP_EXPIRED', lambda: otp.resend(challenge, purpose='login'))
    assert start(otp) != challenge
    assert mailer.send.call_count == 3


def test_enrollment_is_bound_to_user_and_session(setup):
    otp, _, _, _ = setup
    challenge = start(otp, 'enrollment')
    for attrs in ({}, {'expected_user_id': 'u2', 'binding': 'trusted-session'},
                  {'expected_user_id': 'u1', 'binding': 'different-session'}):
        fails('OTP_FORBIDDEN' if attrs.get('expected_user_id') == 'u2' else 'OTP_INVALID',
              lambda: otp.verify(challenge, '012345', purpose='enrollment', **attrs))
    fails('OTP_INVALID', lambda: otp.verify(challenge, '012345', purpose='login'))
    fails('OTP_INVALID', lambda: otp.verify('missing', '012345', purpose='login'))
    assert otp.verify(challenge, '012345', purpose='enrollment', expected_user_id='u1', binding='trusted-session').user_id == 'u1'


@pytest.mark.parametrize('profile', [('test@example.invalid', False), ('changed@example.invalid', True)])
def test_status_or_email_change_blocks_verification(setup, profile):
    otp, store, _, _ = setup
    challenge = start(otp)
    store.profiles['u1'] = profile
    fails('ACCOUNT_INACTIVE', lambda: otp.verify(challenge, '012345', purpose='login'))


def test_inactive_no_send_and_mail_failure_no_record(setup):
    otp, store, mailer, _ = setup
    store.profiles['u1'] = ('test@example.invalid', False)
    fails('ACCOUNT_INACTIVE', lambda: start(otp))
    mailer.send.assert_not_called()
    store.profiles['u1'] = ('test@example.invalid', True)
    mailer.send.side_effect = MailUnavailable()
    with pytest.raises(MailUnavailable): start(otp)
    assert not store.records


def test_single_use_under_concurrency(setup):
    otp, _, _, _ = setup
    challenge = start(otp)
    def verify(_):
        try:
            otp.verify(challenge, '012345', purpose='login')
            return True
        except OTPError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(verify, range(8))) == 1


def test_requires_pepper_and_valid_binding(setup):
    otp, store, mailer, _ = setup
    with pytest.raises(ValueError): EmailOTP(store, mailer, b'weak')
    with pytest.raises(ValueError): otp.start(user_id='u1', purpose='login', binding='')


def test_smtp_ssl_and_failure(monkeypatch, tmp_path):
    password_file = tmp_path / 'secret'
    password_file.write_text('test-only\n')
    for key, value in {'HOST': 'smtp.example.invalid', 'USERNAME': 'fake', 'FROM': 'moodle@example.invalid',
                       'PASSWORD_FILE': str(password_file)}.items():
        monkeypatch.setenv('CORE_OTP_SMTP_' + key, value)
    with patch('app.data.email_otp_mailer.smtplib.SMTP_SSL') as client:
        smtp = client.return_value.__enter__.return_value
        smtp.send_message.return_value = {}
        SMTPMailer().send('student@example.invalid', '012345')
        smtp.login.assert_called_once_with('fake', 'test-only')
        assert '012345' in smtp.send_message.call_args.args[0].get_content()
        smtp.send_message.return_value = {'student@example.invalid': (550, 'rejected')}
        with pytest.raises(MailUnavailable): SMTPMailer().send('student@example.invalid', '012345')
    monkeypatch.delenv('CORE_OTP_SMTP_HOST')
    with pytest.raises(MailUnavailable): SMTPMailer().send('student@example.invalid', '012345')

"""Shared test setup, so that no test ever reaches the real, shared Supabase project.

* By default every test caller is an ACTIVE student (AB#215 guard).
* The security log (#251) records every 401/403 the app answers: tests get an in-memory fake.
* The session cache (#258) is process-wide, so it is emptied around every test."""
import pytest

from app.api.account_guard import get_account_repository
from app.data.session_cache import session_cache
from app.main import app
from app.services import security_log_service


class ActiveStudent:
    def own_account(self, token, user_id):
        return {"role": "student", "status": "active"}


@pytest.fixture(autouse=True)
def active_account_by_default():
    app.dependency_overrides[get_account_repository] = ActiveStudent
    yield
    app.dependency_overrides.pop(get_account_repository, None)


class FakeSecurityLog:
    def __init__(self):
        self.writes = []      # (access_token, status_code, url_path, method)
        self.error = None     # set to an exception to simulate a failing log

    def write(self, access_token, status_code, url_path, method):
        if self.error:
            raise self.error
        self.writes.append((access_token, status_code, url_path, method))
        return True


@pytest.fixture(autouse=True)
def security_log(monkeypatch):
    fake = FakeSecurityLog()
    monkeypatch.setattr(security_log_service, "get_repository", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def empty_session_cache():
    session_cache.clear()
    yield
    session_cache.clear()

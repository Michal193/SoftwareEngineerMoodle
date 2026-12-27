"""Shared test setup. By default every test caller is an ACTIVE student (AB#215 guard),
so tests that do not care about account status never reach the real Supabase."""
import pytest

from app.api.account_guard import get_account_repository
from app.main import app


class ActiveStudent:
    def own_account(self, token, user_id):
        return {"role": "student", "status": "active"}


@pytest.fixture(autouse=True)
def active_account_by_default():
    app.dependency_overrides[get_account_repository] = ActiveStudent
    yield
    app.dependency_overrides.pop(get_account_repository, None)

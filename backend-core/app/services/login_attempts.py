"""Lockout workflow; persistence adapter must serialize by canonical account ID.

Wired to the PostgreSQL adapter; live database verification remains pending.
The transaction must COMMIT rejected attempts, ROLLBACK service failures, and
persist changes across service restarts and concurrent workers.
"""
from dataclasses import dataclass
from app.services.auth_service import InvalidCredentials


@dataclass
class LoginState:
    failed_attempts: int = 0
    locked: bool = False


def authenticate_under_lock(account_id, password, provider, store, *, email):
    rejected = False
    with store.transaction(account_id) as state:
        if state.locked:
            rejected = True
        else:
            try:
                session = provider.authenticate(email, password)
            except InvalidCredentials:
                state.failed_attempts += 1
                state.locked = state.failed_attempts >= 3
                rejected = True
            else:
                state.failed_attempts = 0
    # Exit the store context before raising; the repository must commit rejections.
    if rejected:
        raise InvalidCredentials()
    return session

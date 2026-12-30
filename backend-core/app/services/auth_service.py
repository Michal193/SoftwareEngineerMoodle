"""Login rules. Persistence/provider adapters must enforce atomic account locking."""
from typing import Protocol


class InvalidCredentials(Exception):
    pass


class AccountInactive(Exception):
    """A verified password belongs to an inactive profile."""


class AuthenticationUnavailable(Exception):
    pass


class AuthRepository(Protocol):
    def authenticate_with_lockout(self, username: str, password: str, *, max_failures: int) -> dict:
        """Authenticate and update persisted state atomically per account.

        Reject locked accounts; increment failures and lock at max_failures;
        reset failures on success. Return a real provider session only.
        Raise InvalidCredentials for unknown, incorrect or locked accounts.
        Raise AccountInactive only after verifying the password.
        No SQL or provider schema is assumed by this service.
        """
        ...


def login(username: str, password: str, repository: AuthRepository) -> dict:
    username = username.strip()
    if not username or not password:
        raise InvalidCredentials()
    return repository.authenticate_with_lockout(username, password, max_failures=3)

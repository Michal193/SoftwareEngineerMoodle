"""Business layer for user roles (#237). No HTTP and no direct DB calls here."""
from app.data import role_repository


class RoleNotAssigned(Exception):
    """The user is signed in but has no row in user_roles."""


def get_user_role(access_token: str) -> dict:
    """Fetch the role of the user that owns `access_token`.

    Raises RoleNotAssigned if there is no role row - we never guess a default role,
    because silently giving e.g. 'student' could grant wrong permissions."""
    rows = role_repository.fetch_role_rows(access_token)
    if not rows:
        raise RoleNotAssigned("No role is assigned to this user")
    return {"role": rows[0]["role"]}

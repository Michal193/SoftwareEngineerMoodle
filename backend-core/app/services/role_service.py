"""Business layer for user roles (#237, #240). No HTTP and no direct DB calls here."""
from app.data import role_repository


class RoleNotAssigned(Exception):
    """The user is signed in but has no row in user_roles."""


class RoleForbidden(Exception):
    """The user is signed in, but her/his role (or account status) may not use this endpoint."""


def get_user_role(access_token: str) -> dict:
    """Fetch the role of the user that owns `access_token`.

    Raises RoleNotAssigned if there is no role row - we never guess a default role,
    because silently giving e.g. 'student' could grant wrong permissions."""
    rows = role_repository.fetch_role_rows(access_token)
    if not rows:
        raise RoleNotAssigned("No role is assigned to this user")
    return {"role": rows[0]["role"]}


def authorize(access_token: str, allowed_roles: tuple) -> str:
    """Return the caller's role if it is one of `allowed_roles` (#240).

    The role is read from public.profiles with the caller's own token, so it cannot be
    faked by the client. Missing profile -> RoleNotAssigned; blocked account or a role
    that is not allowed -> RoleForbidden. No default role is ever assumed."""
    rows = role_repository.fetch_profile_rows(access_token)
    if not rows:
        raise RoleNotAssigned("No role is assigned to this user")
    profile = rows[0]
    if profile.get("status") != "active":
        raise RoleForbidden("This account is not active")
    role = profile.get("role")
    if role not in allowed_roles:
        raise RoleForbidden("This role is not allowed to use this endpoint")
    return role

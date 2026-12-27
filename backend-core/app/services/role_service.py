"""Business layer for user roles (#237, #240). No HTTP and no direct DB calls here.

Contract (docs/auth-contract.md): role_service.get_user_role(access_token, user_id) -> str,
identity validated against the provider first, fail closed on a missing/invalid role,
blocked accounts rejected. The role is read from public.profiles."""
from app.data import identity_repository, role_repository
from app.data.role_repository import InvalidAccessToken

ROLES = ("student", "lecturer", "teaching_assistant", "admin")


class RoleNotAssigned(Exception):
    """The user is signed in but has no profile / no valid role."""


class RoleForbidden(Exception):
    """The user is signed in, but her/his account is not active or the role is not allowed."""


def _verified_user_id(access_token: str) -> str:
    """Ask the auth provider who owns the token (never trust decoded JWT claims)."""
    try:
        return identity_repository.SupabaseIdentityRepository().current_user(access_token)["id"]
    except identity_repository.InvalidSession:
        raise InvalidAccessToken("Invalid or expired access token") from None


def get_user_role(access_token: str, user_id: str) -> str:
    """Return the role of `user_id` (read with the user's own token, so RLS applies).

    We never guess a default role: silently giving e.g. 'student' could grant wrong
    permissions. Missing profile or unknown role -> RoleNotAssigned; blocked -> RoleForbidden."""
    rows = role_repository.fetch_profile_rows(access_token, user_id)
    if not rows:
        raise RoleNotAssigned("No role is assigned to this user")
    profile = rows[0]
    if profile.get("status") != "active":
        raise RoleForbidden("This account is not active")
    role = profile.get("role")
    if role not in ROLES:
        raise RoleNotAssigned("No valid role is assigned to this user")
    return role


def get_my_role(access_token: str) -> dict:
    """Role of the signed-in user, after validating the token with the provider."""
    return {"role": get_user_role(access_token, _verified_user_id(access_token))}


def authorize(access_token: str, allowed_roles: tuple) -> str:
    """Return the caller's role if it is one of `allowed_roles` (#240), else RoleForbidden."""
    role = get_my_role(access_token)["role"]
    if role not in allowed_roles:
        raise RoleForbidden("This role is not allowed to use this endpoint")
    return role

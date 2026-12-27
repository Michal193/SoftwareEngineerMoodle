"""Admin rules and account status (AB#209, AB#215, AB#247). No HTTP, no database.

One status field: 'active' or 'inactive'. Only 'active' gives access, so the older
value 'blocked' (before migration 202612280001) is denied in the same way.

- require_active: every protected request checks the CURRENT status in profiles,
  so a user who is deactivated while logged in loses access on her next request,
  even though her access token has not expired yet (AB#215).
- require_admin: admin screens (import AB#205/212, blocking AB#209).
  TODO AB#240 (Yael, RBAC): switch to the shared role check when it is merged.
- change_status: an admin deactivates or reactivates another account (AB#209, AB#247).
"""

ACTIVE, INACTIVE = "active", "inactive"


class AdminError(Exception):
    """Base for the domain errors below (they pass through the data layer unchanged)."""


class AccountUnavailable(Exception):
    pass


class AccountInactive(AdminError):
    pass


class NotAdmin(AdminError):
    pass


class UserNotFound(AdminError):
    pass


class CannotChangeStatus(AdminError):
    pass


def require_active(account: dict | None) -> dict:
    if account is None:
        raise NotAdmin()  # no profile: no access to protected data
    if account.get("status") != ACTIVE:
        raise AccountInactive()
    return account


def require_admin(account: dict | None) -> dict:
    require_active(account)
    if account.get("role") != "admin":
        raise NotAdmin()
    return account


def change_status(admin_id: str, target_id: str, new_status: str, store) -> dict:
    if target_id == admin_id:
        raise CannotChangeStatus("אי אפשר לשנות את הסטטוס של החשבון שלך")
    user = store.get_user(target_id)
    if user is None:
        raise UserNotFound()
    if user["role"] == "admin":
        raise CannotChangeStatus("אי אפשר לשנות סטטוס של מנהל מערכת")
    sessions_revoked = False
    if user["status"] != new_status:
        user = store.set_status(target_id, new_status)
        if user is None:
            raise UserNotFound()
    if new_status == INACTIVE:
        sessions_revoked = store.revoke_sessions(target_id)
    return {"user": user, "sessions_revoked": sessions_revoked}


def search(query: str, store) -> list[dict]:
    query = query.strip()
    if len(query) < 2:
        return []
    return store.search_users(query[:100])

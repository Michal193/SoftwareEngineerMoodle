"""Shared dependencies: the caller must be an ACTIVE account (AB#215), or an active admin.

The status is read from profiles on every request, so blocking takes effect
on the blocked user's next request, without waiting for her token to expire.
"""
from fastapi import Depends, HTTPException

from app.api.profile_routes import Identity, current_identity
from app.data.account_repository import SupabaseAccountRepository
from app.services import user_admin

BLOCKED_DETAIL = "חשבונך נחסם, פנה למזכירות"  # wording from the AC of story 82


def get_account_repository():
    return SupabaseAccountRepository()


def _checked(identity: Identity, repository, rule) -> Identity:
    try:
        rule(repository.own_account(identity.token, identity.user_id))
    except user_admin.AccountBlocked:
        raise HTTPException(status_code=403, detail=BLOCKED_DETAIL,
                            headers={"X-Account-Status": "blocked"}) from None
    except user_admin.NotAdmin:
        raise HTTPException(status_code=403, detail="אין הרשאה לפעולה זו") from None
    except user_admin.AccountUnavailable:
        raise HTTPException(status_code=503, detail="שירות החשבונות אינו זמין כרגע") from None
    return identity


def active_identity(identity: Identity = Depends(current_identity),
                    repository=Depends(get_account_repository)) -> Identity:
    return _checked(identity, repository, user_admin.require_active)


def admin_identity(identity: Identity = Depends(current_identity),
                   repository=Depends(get_account_repository)) -> Identity:
    return _checked(identity, repository, user_admin.require_admin)

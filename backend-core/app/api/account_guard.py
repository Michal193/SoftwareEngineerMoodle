"""Shared dependencies: the caller must be an ACTIVE account (AB#215), or an active admin.

The status is read from profiles on every request, so deactivation takes effect
on the inactive user's next request, without waiting for her token to expire.
"""
from fastapi import Depends, HTTPException

from app.api.profile_routes import Identity, current_identity
from app.data.account_repository import SupabaseAccountRepository
from app.services import user_admin

# The code is the same one the login returns (AB#245). The browser reads it from the body:
# a custom response header is hidden from the frontend, which runs on another origin.
INACTIVE_DETAIL = {"code": "ACCOUNT_INACTIVE",
                   "message": "חשבונך נחסם, פנה למזכירות"}  # wording from the AC of story 82


def get_account_repository():
    return SupabaseAccountRepository()


def _checked(identity: Identity, repository, rule) -> Identity:
    try:
        rule(repository.own_account(identity.token, identity.user_id))
    except user_admin.AccountInactive:
        raise HTTPException(status_code=403, detail=INACTIVE_DETAIL) from None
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

"""GET /api/core/security-log - an active admin reads the security log (#259, AB#242).

1. require_roles("admin") (RBAC, #240): 401 without a valid token, 403 for any other role.
2. The database function read_audit_log() (AB#213) checks again that the caller is an ACTIVE ADMIN.
   It is called with the caller's own token, never with service_role.
"""
from fastapi import APIRouter, Depends, Header, HTTPException, Query

from app.api.rbac import bearer_token, require_roles
from app.data.audit_repository import AuditLogForbidden, AuditLogUnavailable
from app.data.security_log_repository import SupabaseSecurityLogRepository
from app.services import security_log_service

router = APIRouter()


def get_security_log_repository():
    return SupabaseSecurityLogRepository()


@router.get("/security-log")
def read_security_log(
    limit: int = Query(security_log_service.DEFAULT_LIMIT, ge=1, le=security_log_service.MAX_LIMIT),
    before: int | None = Query(None, ge=1, description="Return rows older than this id (paging)"),
    status_code: int | None = Query(None, description="Only 401 or only 403"),
    _role: str = Depends(require_roles("admin")),
    authorization: str | None = Header(default=None),
    repository=Depends(get_security_log_repository),
):
    token = bearer_token(authorization)
    try:
        return security_log_service.read_log(token, repository, limit, before, status_code)
    except security_log_service.InvalidQuery as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except AuditLogForbidden:
        raise HTTPException(status_code=403, detail="רק מנהלת פעילה יכולה לצפות ביומן האבטחה") from None
    except AuditLogUnavailable:
        raise HTTPException(status_code=503, detail="יומן האבטחה אינו זמין כרגע") from None

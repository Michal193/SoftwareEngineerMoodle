"""GET /api/core/audit-log - an active admin reads the audit log (AB#213, US 84).

1. current_identity checks the token with Supabase Auth (401 if missing or invalid).
2. The database function read_audit_log() checks that the caller is an ACTIVE ADMIN
   (403 otherwise). It is called with the caller's own token, never with service_role.
3. Before both: require_roles("admin") (RBAC, AB#240) answers 403 early for non-admins
   (Yael's middleware, #251, logs every 401/403 in this same log, AB#283).
   The database check stays as the final word.
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.profile_routes import Identity, current_identity
from app.api.rbac import require_roles
from app.data.audit_repository import AuditLogForbidden, AuditLogUnavailable, SupabaseAuditRepository
from app.services import audit_service

router = APIRouter()


def get_audit_repository():
    return SupabaseAuditRepository()


require_admin = require_roles("admin")


@router.get("/audit-log")
def read_audit_log(
    limit: int = Query(audit_service.DEFAULT_LIMIT, ge=1, le=audit_service.MAX_LIMIT),
    before: int | None = Query(None, ge=1, description="Return rows older than this id (paging)"),
    user_id: str | None = Query(None, description="Only rows about this user"),
    _role: str = Depends(require_admin),
    identity: Identity = Depends(current_identity),
    repository=Depends(get_audit_repository),
):
    try:
        return audit_service.read_log(identity.token, repository, limit, before, user_id)
    except audit_service.InvalidQuery as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except AuditLogForbidden:
        raise HTTPException(status_code=403, detail="רק מנהלת פעילה יכולה לצפות ביומן הביקורת") from None
    except AuditLogUnavailable:
        raise HTTPException(status_code=503, detail="יומן הביקורת אינו זמין כרגע") from None

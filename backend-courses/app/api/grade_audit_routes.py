"""GET /api/courses/audit-logs - an active admin reads the log of grade saves (AB#279, US 115)."""
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import AwareDatetime

from app.data.supabase_client import SupabaseNotConfigured, SupabaseResponseError
from app.services import authorization_service, grade_audit_service

MAX_ID = 2**63 - 1  # the largest id the database column can hold

router = APIRouter()


def get_current_admin(
    authorization: str | None = Header(default=None),
) -> authorization_service.AdminPrincipal:
    try:
        return authorization_service.authenticate_admin(authorization)
    except authorization_service.AdminAuthenticationRequired:
        raise HTTPException(
            status_code=401,
            detail="Admin authentication is required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except authorization_service.AdminNotAuthorized:
        raise HTTPException(status_code=403, detail="Only an active admin can read the grade log")
    except authorization_service.AuthenticationProviderUnavailable:
        raise HTTPException(status_code=503, detail="Admin verification is not available")


@router.get("/audit-logs", summary="Read the log of grade and feedback saves (admins only)")
def list_grade_audit_logs(
    submission_id: str | None = Query(None, min_length=1, max_length=100),
    date_from: AwareDatetime | None = Query(None, description="Saved at or after this time"),
    date_to: AwareDatetime | None = Query(None, description="Saved before this time"),
    before: int | None = Query(None, ge=1, le=MAX_ID, description="Return rows older than this id (paging)"),
    limit: int = Query(
        grade_audit_service.DEFAULT_LIMIT, ge=1, le=grade_audit_service.MAX_LIMIT
    ),
    admin: authorization_service.AdminPrincipal = Depends(get_current_admin),
):
    try:
        return grade_audit_service.list_logs(admin, submission_id, date_from, date_to, before, limit)
    except grade_audit_service.InvalidDateRange:
        raise HTTPException(status_code=422, detail="date_from must be earlier than date_to")
    except SupabaseNotConfigured:
        raise HTTPException(status_code=503, detail="Supabase is not configured")
    except (SupabaseResponseError, httpx.HTTPError):
        raise HTTPException(status_code=502, detail="The grade log could not be read")

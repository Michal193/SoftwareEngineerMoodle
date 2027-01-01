"""Admin-only integration API for Shira and Michal (#265)."""
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from app.data.identity_repository import SupabaseIdentityRepository, InvalidSession, IdentityUnavailable
from app.data.admin_repository import AdminRepository
from app.data.admin_invitations import SupabaseInvitations
from app.services.admin_service import create_user, AdminForbidden, AdminUnavailable

router = APIRouter(prefix='/admin', tags=['core-admin'])


def get_identity():
    return SupabaseIdentityRepository()


def get_repository():
    return AdminRepository()


def get_invitations():
    return SupabaseInvitations()


def verified_actor(authorization: str | None = Header(default=None), identity=Depends(get_identity)):
    scheme, _, token = (authorization or '').partition(' ')
    if scheme.lower() != 'bearer' or not token.strip():
        raise HTTPException(401, 'Authentication required')
    try:
        return str(UUID(identity.current_user(token.strip())['id']))
    except (InvalidSession, ValueError, KeyError, TypeError):
        raise HTTPException(401, 'Invalid session') from None
    except IdentityUnavailable:
        raise HTTPException(503, 'Identity service unavailable') from None


def wrap(operation):
    try:
        return operation()
    except AdminForbidden:
        raise HTTPException(403, 'Active administrator required') from None
    except AdminUnavailable:
        raise HTTPException(503, 'Administration service unavailable') from None


class ExistingIds(BaseModel):
    model_config = ConfigDict(extra='forbid')
    national_ids: list[str] = Field(max_length=1000)


@router.post('/imports/existing-ids')
def existing_ids(body: ExistingIds, actor=Depends(verified_actor), repository=Depends(get_repository)):
    import re
    if any(not re.fullmatch(r'[0-9]{9}', value) for value in body.national_ids):
        raise HTTPException(422, 'Invalid input')
    def operation():
        with repository.authorized(actor) as admin:
            return {'national_ids': admin.existing_ids(body.national_ids)}
    return wrap(operation)


@router.post('/imports/users')
def import_user(body: dict, actor=Depends(verified_actor), repository=Depends(get_repository),
                invitations=Depends(get_invitations)):
    # One row per call; the CSV importer owns preview, iteration and final report.
    # Invalid rows still require authorization, to keep this an admin-only API.
    def operation():
        with repository.authorized(actor):
            pass
        return create_user(actor, body, repository, invitations)
    return wrap(operation)


@router.get('/audit-log')
def audit_log(before: int | None = Query(default=None, gt=0), limit: int = Query(default=100, ge=1, le=200),
              actor=Depends(verified_actor), repository=Depends(get_repository)):
    def operation():
        with repository.authorized(actor) as admin:
            return {'events': admin.audit(before, limit)}
    return wrap(operation)

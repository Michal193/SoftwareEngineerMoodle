from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
import httpx
from app.data.supabase_client import SupabaseNotConfigured
from app.data.role_repository import InvalidAccessToken
from app.data.identity_repository import IdentityUnavailable
from app.services import infra_check, role_service
from app.api.rbac import require_roles

router = APIRouter()


class CheckIn(BaseModel):
    message: str
    author: str = "anonymous"


@router.get("/ping")
def ping():
    return {"domain": "core", "pong": True}


def _wrap(fn):
    try:
        return fn()
    except SupabaseNotConfigured as e:
        raise HTTPException(status_code=503, detail=str(e))
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Supabase error: {e.response.text}")
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Cannot reach Supabase: {e}")


@router.post("/infra-check")
def post_check(body: CheckIn):
    return _wrap(lambda: infra_check.create_check(body.message, body.author))


@router.get("/infra-check")
def get_checks():
    return _wrap(lambda: infra_check.latest_checks())


def _bearer_token(authorization: str | None) -> str:
    """Extract the access_token from 'Authorization: Bearer <token>' (HTTP concern)."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header")
    return token.strip()


@router.get("/me/role")
def get_my_role(authorization: str | None = Header(default=None)):
    """Return the role of the signed-in user (read from the DB with her/his access_token)."""
    token = _bearer_token(authorization)
    try:
        return _wrap(lambda: role_service.get_my_role(token))
    except IdentityUnavailable:
        raise HTTPException(status_code=503, detail="Identity service unavailable")
    except role_service.RoleForbidden as e:
        raise HTTPException(status_code=403,
                            detail={"code": "FORBIDDEN_ROLE", "message": str(e)})
    except InvalidAccessToken as e:
        raise HTTPException(status_code=401, detail=str(e))
    except role_service.RoleNotAssigned as e:
        # Explicit error (not 404/empty body) so the frontend can show a clear message.
        raise HTTPException(status_code=403,
                            detail={"code": "ROLE_NOT_ASSIGNED", "message": str(e)})


# --- #240: endpoints protected by role guards (also used to test unauthorized access, #257) ---
@router.get("/admin/ping")
def admin_ping(role: str = Depends(require_roles("admin"))):
    """Admin only."""
    return {"ok": True, "role": role}


@router.get("/staff/ping")
def staff_ping(role: str = Depends(require_roles("lecturer", "teaching_assistant", "admin"))):
    """Lecturers, teaching assistants and admins - students get 403."""
    return {"ok": True, "role": role}

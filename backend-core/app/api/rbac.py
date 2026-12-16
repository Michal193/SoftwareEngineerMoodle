"""RBAC guards for FastAPI endpoints (#240). HTTP concerns only; the decision is in role_service.

Usage:
    @router.get("/something")
    def something(role: str = Depends(require_roles("admin"))): ...
"""
import httpx
from fastapi import Header, HTTPException
from app.data.supabase_client import SupabaseNotConfigured
from app.data.identity_repository import IdentityUnavailable
from app.data.role_repository import InvalidAccessToken
from app.services import role_service

ALL_ROLES = role_service.ROLES


def bearer_token(authorization: str | None) -> str:
    """Extract the access_token from 'Authorization: Bearer <token>'."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="Missing or malformed Authorization header",
                            headers={"WWW-Authenticate": "Bearer"})
    return token.strip()


def require_roles(*allowed_roles: str):
    """Build a dependency that lets only `allowed_roles` through.

    401 = no/invalid token, 403 = signed in but not allowed, 503/502 = Supabase problem.
    Returns the caller's role so the endpoint can use it."""
    unknown = set(allowed_roles) - set(ALL_ROLES)
    if unknown or not allowed_roles:
        raise ValueError(f"require_roles needs known roles, got {allowed_roles}")

    def dependency(authorization: str | None = Header(default=None)) -> str:
        token = bearer_token(authorization)
        try:
            return role_service.authorize(token, allowed_roles)
        except InvalidAccessToken as e:
            raise HTTPException(status_code=401, detail=str(e),
                                headers={"WWW-Authenticate": "Bearer"})
        except role_service.RoleNotAssigned as e:
            raise HTTPException(status_code=403,
                                detail={"code": "ROLE_NOT_ASSIGNED", "message": str(e)})
        except role_service.RoleForbidden as e:
            raise HTTPException(status_code=403,
                                detail={"code": "FORBIDDEN_ROLE", "message": str(e)})
        except IdentityUnavailable:
            raise HTTPException(status_code=503, detail="Identity service unavailable")
        except SupabaseNotConfigured as e:
            raise HTTPException(status_code=503, detail=str(e))
        except httpx.HTTPError:
            raise HTTPException(status_code=502, detail="Cannot reach Supabase")

    return dependency

from dataclasses import dataclass, field
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from app.data.identity_repository import SupabaseIdentityRepository, InvalidSession, IdentityUnavailable
from app.data.profile_repository import SupabaseProfileRepository
from app.services import profile_service

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Identity:
    user_id: str
    token: str = field(repr=False)


class MobileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mobile: str = Field(max_length=32)


class ProfileResponse(BaseModel):
    full_name: str | None = None
    national_id: str | None = None
    academic_email: str | None = None
    mobile: str | None = None
    is_2fa_enabled: bool | None = None


def get_identity_repository():
    return SupabaseIdentityRepository()


def get_profile_repository():
    return SupabaseProfileRepository()


def current_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    repository=Depends(get_identity_repository),
):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="נדרשת התחברות", headers={"WWW-Authenticate": "Bearer"})
    try:
        user = repository.current_user(credentials.credentials)
    except InvalidSession:
        raise HTTPException(status_code=401, detail="ההתחברות אינה בתוקף", headers={"WWW-Authenticate": "Bearer"}) from None
    except IdentityUnavailable:
        raise HTTPException(status_code=503, detail="שירות האימות אינו זמין כרגע") from None
    return Identity(user_id=user["id"], token=credentials.credentials)


def _profile_result(action):
    try:
        return action()
    except profile_service.InvalidMobile:
        raise HTTPException(status_code=422, detail="יש להזין מספר נייד תקין") from None
    except profile_service.ProfileNotFound:
        raise HTTPException(status_code=404, detail="טרם הוגדר פרופיל לחשבון") from None
    except profile_service.ProfileUnavailable:
        raise HTTPException(status_code=503, detail="שירות הפרופיל אינו זמין כרגע") from None


@router.get("/profile", response_model=ProfileResponse, response_model_exclude_unset=True)
def get_profile(identity: Identity = Depends(current_identity), repository=Depends(get_profile_repository)):
    profile = _profile_result(lambda: profile_service.get_profile(identity.token, identity.user_id, repository))
    from app.data.two_factor_sessions import rollout_requested, create_two_factor_service
    if rollout_requested():
        from app.api.two_factor_routes import perform
        try:
            profile["is_2fa_enabled"] = perform(create_two_factor_service, lambda service: service.status(identity))
        except HTTPException as error:
            # Rollout/configuration can temporarily make the optional settings unavailable.
            # Identity assurance and profile access have already been checked above.
            # Never report "disabled" when the state is unknown, or swallow a denial.
            if error.status_code != 503:
                raise
    return profile


@router.patch("/profile", response_model=ProfileResponse, response_model_exclude_unset=True)
def update_mobile(body: MobileUpdate, identity: Identity = Depends(current_identity),
                  repository=Depends(get_profile_repository)):
    return _profile_result(lambda: profile_service.update_mobile(identity.token, identity.user_id,
                                                                body.mobile, repository))

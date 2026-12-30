from fastapi import APIRouter, Depends, HTTPException
from typing import Literal
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, ValidationError
from app.data.registration_repository import SupabaseRegistrationRepository
from app.services import registration_service
from pydantic import BaseModel, Field, SecretStr
from app.data.auth_repository import SupabaseAuthRepository
from app.services import auth_service
from app.data import token_age
from app.api.two_factor_routes import get_two_factor_factory, perform

router = APIRouter()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=1024)


def get_auth_repository():
    return SupabaseAuthRepository()


class SessionUser(BaseModel):
    id: str = Field(min_length=1)
    username: str = Field(min_length=1)
    role: Literal["student", "lecturer", "teaching_assistant", "admin"]


class LoginResponse(BaseModel):
    access_token: str = Field(min_length=1, repr=False)
    token_type: Literal["bearer"]
    expires_in: int = Field(gt=0, strict=True)
    user: SessionUser


class PendingLogin(BaseModel):
    status: Literal["PENDING_2FA"]
    challenge_id: str
    retry_after_seconds: int


@router.post("/auth/login", response_model=LoginResponse | PendingLogin)
def login(body: LoginRequest, repository=Depends(get_auth_repository), otp_factory=Depends(get_two_factor_factory)):
    try:
        session = auth_service.login(body.username, body.password.get_secret_value(), repository)
        try:
            if session.get("requires_2fa") is True:
                return PendingLogin.model_validate(perform(otp_factory, lambda service: service.start_login(session)))
            response = LoginResponse.model_validate(session)
        except ValidationError:
            raise auth_service.AuthenticationUnavailable() from None
        # #248: the session the browser is told about never outlasts the 15-minute server policy
        response.expires_in = min(response.expires_in, token_age.max_age_seconds())
        return response
    except auth_service.InvalidCredentials:
        raise HTTPException(status_code=401, detail="שם משתמש או סיסמה שגויים") from None
    except auth_service.AccountInactive:
        raise HTTPException(status_code=403, detail={"code": "ACCOUNT_INACTIVE"}) from None
    except auth_service.AuthenticationUnavailable:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from None


# The public registration endpoint does not accept a user-selected role.


class RegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    national_id: str = Field(pattern=r"^[0-9]{9}$")
    email: str = Field(min_length=1, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=1024)


class RegistrationResponse(BaseModel):
    status: Literal["accepted"] = "accepted"
    message: str = "בקשת ההרשמה התקבלה. אם נדרש אימות כתובת, בדקו את תיבת הדואר."


def get_registration_repository():
    return SupabaseRegistrationRepository()


@router.post("/auth/register", status_code=202, response_model=RegistrationResponse)
def register(body: dict, repository=Depends(get_registration_repository)):
    # Validate manually to avoid echoing submitted password input in 422 errors.
    try:
        request = RegistrationRequest.model_validate(body)
    except ValidationError:
        return JSONResponse(status_code=422, content={"detail": "פרטי ההרשמה אינם תקינים"})
    try:
        registration_service.register(request.first_name, request.last_name, request.national_id, request.email,
                                      request.password.get_secret_value(), repository)
    except registration_service.InvalidRegistration as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except registration_service.EmailAlreadyRegistered:
        raise HTTPException(status_code=409, detail="כתובת האימייל כבר רשומה במערכת. נסי להתחבר.") from None
    except registration_service.RegistrationUnavailable:
        raise HTTPException(status_code=503, detail="שירות ההרשמה אינו זמין כרגע") from None
    return RegistrationResponse()

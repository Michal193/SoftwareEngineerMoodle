"""Password reset endpoints (AB#217, AB#219). Public: the user is not logged in."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.data.password_reset_repository import SupabasePasswordResetRepository
from app.services import password_reset

router = APIRouter(prefix="/auth/password-reset")
bearer = HTTPBearer(auto_error=False)
SENT = "אם הכתובת רשומה במערכת, נשלח אליה קישור חד-פעמי לאיפוס הסיסמה."


def get_reset_repository():
    return SupabasePasswordResetRepository()


class ResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1, max_length=254)


class NewPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(min_length=1, max_length=1024)


@router.post("", status_code=202)
def request_reset(body: ResetRequest, repository=Depends(get_reset_repository)):
    """AB#217: always the same answer, so it never reveals whether an account exists."""
    try:
        password_reset.request_reset(body.email, repository)
    except password_reset.PasswordRejected as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except password_reset.TooManyRequests:
        raise HTTPException(status_code=429, detail="נשלחו יותר מדי בקשות. נסי שוב בעוד כמה דקות.") from None
    except password_reset.ResetUnavailable:
        raise HTTPException(status_code=503, detail="שירות איפוס הסיסמה אינו זמין כרגע") from None
    return {"status": "accepted", "message": SENT}


@router.post("/complete")
def complete_reset(body: dict, credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                   repository=Depends(get_reset_repository)):
    """AB#219: the bearer token is the one-time token from the email link."""
    try:
        request = NewPassword.model_validate(body)  # manual, so 422 never echoes the password
    except ValidationError:
        return JSONResponse(status_code=422, content={"detail": password_reset.PASSWORD_HINT})
    token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else ""
    try:
        password_reset.complete_reset(token, request.password.get_secret_value(), repository)
    except password_reset.InvalidResetLink:
        raise HTTPException(status_code=401, detail="הקישור פג תוקף או כבר נוצל. יש לבקש קישור חדש.") from None
    except password_reset.PasswordRejected as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except password_reset.ResetUnavailable:
        raise HTTPException(status_code=503, detail="שירות איפוס הסיסמה אינו זמין כרגע") from None
    return {"status": "updated", "message": "הסיסמה עודכנה. אפשר להתחבר עם הסיסמה החדשה."}

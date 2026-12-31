from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from app.api.profile_routes import Identity, current_identity
from app.data.two_factor_sessions import create_two_factor_service
from app.services.auth_service import AuthenticationUnavailable
from app.services.email_otp import OTPError

router = APIRouter(prefix='/auth/2fa', tags=['email-2fa'])


def get_two_factor_factory():
    return create_two_factor_service


def otp_http_error(error):
    statuses = {'OTP_INVALID': 400, 'OTP_EXPIRED': 410, 'OTP_TOO_MANY_ATTEMPTS': 429,
                'OTP_COOLDOWN': 429, 'OTP_FORBIDDEN': 403, 'OTP_REQUIRED': 403, 'ACCOUNT_INACTIVE': 403}
    detail = {'code': error.code}
    if error.retry_after_seconds is not None:
        detail['retry_after_seconds'] = error.retry_after_seconds
    return HTTPException(statuses.get(error.code, 503), detail=detail)


def perform(factory, operation):
    try:
        return operation(factory())
    except OTPError as error:
        raise otp_http_error(error) from None
    except (AuthenticationUnavailable, ValidationError):
        raise HTTPException(503, detail={'code': 'OTP_UNAVAILABLE'}) from None


class ChallengeBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    challenge_id: str = Field(min_length=43, max_length=43, pattern=r'^[A-Za-z0-9_-]+$')


class VerifyBody(ChallengeBody):
    code: str = Field(pattern=r'^[0-9]{6}$')


@router.post('/login/verify')
def verify_login(body: VerifyBody, factory=Depends(get_two_factor_factory)):
    from app.api.auth_routes import LoginResponse
    return perform(factory, lambda service: LoginResponse.model_validate(service.verify_login(body.challenge_id, body.code)))


@router.post('/login/resend')
def resend_login(body: ChallengeBody, factory=Depends(get_two_factor_factory)):
    return perform(factory, lambda service: service.resend_login(body.challenge_id))


@router.post('/enrollment/start')
def start_enrollment(identity: Identity = Depends(current_identity), factory=Depends(get_two_factor_factory)):
    return perform(factory, lambda service: service.start_enrollment(identity))


@router.post('/enrollment/verify')
def verify_enrollment(body: VerifyBody, identity: Identity = Depends(current_identity),
                      factory=Depends(get_two_factor_factory)):
    return perform(factory, lambda service: service.verify_enrollment(identity, body.challenge_id, body.code))


@router.post('/enrollment/resend')
def resend_enrollment(body: ChallengeBody, identity: Identity = Depends(current_identity),
                      factory=Depends(get_two_factor_factory)):
    return perform(factory, lambda service: service.resend_enrollment(identity, body.challenge_id))


@router.delete('/settings')
def disable(identity: Identity = Depends(current_identity), factory=Depends(get_two_factor_factory)):
    return perform(factory, lambda service: service.disable(identity))


@router.get('/settings')
def settings(identity: Identity = Depends(current_identity), factory=Depends(get_two_factor_factory)):
    return perform(factory, lambda service: {'is_2fa_enabled': service.status(identity)})

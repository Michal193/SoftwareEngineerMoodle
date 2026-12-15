"""Pluggable student identity and enrollment checks for course resources."""

from dataclasses import dataclass


class StudentAuthenticationRequired(Exception):
    pass


class AuthenticationRequired(Exception):
    pass


class AuthenticationProviderUnavailable(Exception):
    pass


class EnrollmentAuthorizationUnavailable(Exception):
    pass


class LecturerAuthorizationUnavailable(Exception):
    pass


class LecturerAccessDenied(Exception):
    pass


@dataclass(frozen=True)
class StudentPrincipal:
    student_id: str
    access_token: str


@dataclass(frozen=True)
class LecturerPrincipal:
    lecturer_id: str
    access_token: str


def authenticate_student(authorization: str | None) -> StudentPrincipal:
    if not authorization:
        raise StudentAuthenticationRequired

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip() or any(
        character.isspace() for character in token.strip()
    ):
        raise StudentAuthenticationRequired

    # This service has no verified identity-provider contract on this branch.
    # Replace this adapter once the Core authentication contract is available.
    raise AuthenticationProviderUnavailable


def authenticate_lecturer(authorization: str | None) -> LecturerPrincipal:
    if not authorization:
        raise AuthenticationRequired

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip() or any(
        character.isspace() for character in token.strip()
    ):
        raise AuthenticationRequired

    # Fail closed until Core provides a verified identity and role contract.
    raise AuthenticationProviderUnavailable


def verify_lecturer_course_access(lecturer_id: str, course_id: str) -> bool:
    # Fail closed until the Core service provides a verified course-role check.
    raise LecturerAuthorizationUnavailable


def verify_student_enrollment(student_id: str, course_id: str) -> bool:
    # Fail closed until the enrollment source is provided by the Core service.
    raise EnrollmentAuthorizationUnavailable

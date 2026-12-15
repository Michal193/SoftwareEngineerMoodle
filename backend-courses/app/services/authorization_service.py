"""Fail-closed identity and course authorization checks for course resources."""

from dataclasses import dataclass


class StudentAuthenticationRequired(Exception):
    pass


class AuthenticationProviderUnavailable(Exception):
    pass


class EnrollmentAuthorizationUnavailable(Exception):
    pass


class LecturerAuthenticationRequired(Exception):
    pass


class LecturerAuthenticationUnavailable(Exception):
    pass


class LecturerAuthorizationUnavailable(Exception):
    pass


class CourseLecturerForbidden(Exception):
    pass


@dataclass(frozen=True)
class StudentPrincipal:
    student_id: str
    access_token: str


@dataclass(frozen=True)
class LecturerPrincipal:
    lecturer_id: str
    access_token: str


def authenticate_lecturer(authorization: str | None) -> LecturerPrincipal:
    if not authorization:
        raise LecturerAuthenticationRequired

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip() or any(
        character.isspace() for character in token.strip()
    ):
        raise LecturerAuthenticationRequired

    # Fail closed until Core provides a verified lecturer identity contract.
    raise LecturerAuthenticationUnavailable


def verify_course_lecturer(lecturer_id: str, course_id: str) -> bool:
    # Fail closed until Core provides a course-lecturer verification provider.
    raise LecturerAuthorizationUnavailable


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


def verify_student_enrollment(student_id: str, course_id: str) -> bool:
    # Fail closed until the enrollment source is provided by the Core service.
    raise EnrollmentAuthorizationUnavailable

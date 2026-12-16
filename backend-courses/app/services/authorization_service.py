"""Pluggable student identity and enrollment checks for course resources."""

from dataclasses import dataclass

import httpx

from app.data import supabase_client


class StudentAuthenticationRequired(Exception):
    pass


class LecturerAuthenticationRequired(Exception):
    pass


class AuthenticationProviderUnavailable(Exception):
    pass


class EnrollmentAuthorizationUnavailable(Exception):
    pass


class LecturerNotAuthorized(Exception):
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

    token = token.strip()
    try:
        student_id = supabase_client.get_authenticated_user(token)
    except (supabase_client.SupabaseNotConfigured, supabase_client.SupabaseResponseError, httpx.HTTPError):
        raise AuthenticationProviderUnavailable from None
    if student_id is None:
        raise StudentAuthenticationRequired
    return StudentPrincipal(student_id, token)


def verify_student_enrollment(student: StudentPrincipal, course_id: str) -> bool:
    try:
        rows = supabase_client.select_as_user("course_memberships", student.access_token, {
            "select": "course_id",
            "course_id": f"eq.{course_id}",
            "user_id": f"eq.{student.student_id}",
            "role": "eq.student",
            "limit": 1,
        })
    except (supabase_client.SupabaseNotConfigured, supabase_client.SupabaseResponseError, httpx.HTTPError):
        raise EnrollmentAuthorizationUnavailable from None
    return bool(rows)


    # This service has no verified identity-provider contract on this branch.
    # Replace this adapter once the Core authentication contract is available.
    raise AuthenticationProviderUnavailable


def authenticate_lecturer(authorization: str | None) -> LecturerPrincipal:
    if not authorization:
        raise LecturerAuthenticationRequired

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip() or any(
        character.isspace() for character in token.strip()
    ):
        raise LecturerAuthenticationRequired

    # This service has no verified identity-provider contract on this branch.
    # Replace this adapter once the Core authentication contract is available.
    raise AuthenticationProviderUnavailable


def verify_lecturer_course_access(lecturer_id: str, course_id: str) -> bool:
    # Fail closed until the course-access source is provided by the Core service.
    raise EnrollmentAuthorizationUnavailable

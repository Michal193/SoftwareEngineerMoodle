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


class AdminAuthenticationRequired(Exception):
    pass


class AdminNotAuthorized(Exception):
    pass


@dataclass(frozen=True)
class AdminPrincipal:
    admin_id: str
    access_token: str


@dataclass(frozen=True)
class StudentPrincipal:
    student_id: str
    access_token: str


@dataclass(frozen=True)
class LecturerPrincipal:
    lecturer_id: str
    access_token: str


@dataclass(frozen=True)
class UserPrincipal:
    """Any signed-in user, whatever her role is."""
    user_id: str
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


def authenticate_admin(authorization: str | None) -> AdminPrincipal:
    """The caller is signed in and is an active admin in Core's profiles table."""
    try:
        # The student check validates only the token itself, so it fits every signed-in user.
        user = authenticate_student(authorization)
    except StudentAuthenticationRequired:
        raise AdminAuthenticationRequired from None

    try:
        profiles = supabase_client.select_as_user("profiles", user.access_token, {
            "select": "role,status",
            "id": f"eq.{user.student_id}",
            "limit": 1,
        })
    except (supabase_client.SupabaseNotConfigured, supabase_client.SupabaseResponseError, httpx.HTTPError):
        raise AuthenticationProviderUnavailable from None
    if not profiles or profiles[0].get("role") != "admin" or profiles[0].get("status") != "active":
        raise AdminNotAuthorized
    return AdminPrincipal(user.student_id, user.access_token)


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


def authenticate_lecturer(authorization: str | None) -> LecturerPrincipal:
    if not authorization:
        raise LecturerAuthenticationRequired

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip() or any(
        character.isspace() for character in token.strip()
    ):
        raise LecturerAuthenticationRequired

    token = token.strip()
    try:
        lecturer_id = supabase_client.get_authenticated_user(token)
        if lecturer_id is None:
            raise LecturerAuthenticationRequired
        profiles = supabase_client.select_as_user(
            "profiles",
            token,
            {
                "select": "role,status",
                "id": f"eq.{lecturer_id}",
                "limit": 1,
            },
        )
    except LecturerAuthenticationRequired:
        raise
    except (
        supabase_client.SupabaseNotConfigured,
        supabase_client.SupabaseResponseError,
        httpx.HTTPError,
    ):
        raise AuthenticationProviderUnavailable from None

    if not profiles:
        raise LecturerNotAuthorized
    profile = profiles[0]
    if (
        profile.get("role") not in {"lecturer", "teaching_assistant"}
        or profile.get("status") != "active"
    ):
        raise LecturerNotAuthorized
    return LecturerPrincipal(lecturer_id, token)


def authenticate_submission_reader(
    authorization: str | None,
) -> LecturerPrincipal | StudentPrincipal:
    if not authorization:
        raise LecturerAuthenticationRequired

    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip() or any(
        character.isspace() for character in token.strip()
    ):
        raise LecturerAuthenticationRequired

    token = token.strip()
    try:
        user_id = supabase_client.get_authenticated_user(token)
        if user_id is None:
            raise LecturerAuthenticationRequired
        profiles = supabase_client.select_as_user(
            "profiles",
            token,
            {
                "select": "role,status",
                "id": f"eq.{user_id}",
                "limit": 1,
            },
        )
    except LecturerAuthenticationRequired:
        raise
    except (
        supabase_client.SupabaseNotConfigured,
        supabase_client.SupabaseResponseError,
        httpx.HTTPError,
    ):
        raise AuthenticationProviderUnavailable from None

    if not profiles or profiles[0].get("status") != "active":
        raise LecturerNotAuthorized

    role = profiles[0].get("role")
    if role in {"lecturer", "teaching_assistant"}:
        return LecturerPrincipal(user_id, token)
    if role == "student":
        return StudentPrincipal(user_id, token)
    raise LecturerNotAuthorized


def verify_lecturer_course_access(
    lecturer_id: str,
    course_id: str,
    access_token: str,
) -> bool:
    try:
        rows = supabase_client.select_as_user(
            "course_memberships",
            access_token,
            {
                "select": "course_id",
                "course_id": f"eq.{course_id}",
                "user_id": f"eq.{lecturer_id}",
                "role": "in.(lecturer,teaching_assistant)",
                "limit": 1,
            },
        )
    except (
        supabase_client.SupabaseNotConfigured,
        supabase_client.SupabaseResponseError,
        httpx.HTTPError,
    ):
        raise EnrollmentAuthorizationUnavailable from None
    return bool(rows)


def authenticate_user(authorization: str | None) -> UserPrincipal:
    # The student check validates only the token itself, so it fits every signed-in user.
    user = authenticate_student(authorization)
    return UserPrincipal(user.student_id, user.access_token)


def verify_course_membership(user: UserPrincipal, course_id: str) -> bool:
    """True when the user belongs to the course, in any role."""
    try:
        rows = supabase_client.select_as_user("course_memberships", user.access_token, {
            "select": "course_id",
            "course_id": f"eq.{course_id}",
            "user_id": f"eq.{user.user_id}",
            "limit": 1,
        })
    except (supabase_client.SupabaseNotConfigured, supabase_client.SupabaseResponseError, httpx.HTTPError):
        raise EnrollmentAuthorizationUnavailable from None
    return bool(rows)

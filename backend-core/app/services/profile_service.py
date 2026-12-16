"""Own-profile rules. The shared database schema belongs to the import team."""
import re


class ProfileUnavailable(Exception):
    pass


class ProfileNotFound(Exception):
    pass


class InvalidMobile(Exception):
    pass


PROFILE_FIELDS = ("full_name", "national_id", "academic_email", "mobile")


def _public_profile(row):
    if row is None:
        raise ProfileNotFound()
    if not isinstance(row, dict):
        raise ProfileUnavailable()
    return {name: row.get(name) for name in PROFILE_FIELDS}


def get_profile(token, user_id, repository):
    return _public_profile(repository.get_profile(token, user_id))


def update_mobile(token, user_id, mobile, repository):
    # Allow common presentation separators, but store a consistent phone value.
    mobile = mobile.strip().replace(" ", "").replace("-", "")
    if mobile and not re.fullmatch(r"\+?[0-9]{7,15}", mobile):
        raise InvalidMobile()
    return _public_profile(repository.update_mobile(token, user_id, mobile))

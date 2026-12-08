"""Self-registration policy, independent of HTTP and database details."""
import re


class InvalidRegistration(Exception):
    pass


class EmailAlreadyRegistered(Exception):
    pass


class RegistrationUnavailable(Exception):
    pass


def register(first_name: str, last_name: str, national_id: str, email: str, password: str, repository) -> None:
    first_name, last_name = first_name.strip(), last_name.strip()
    email = email.strip().lower()
    if not first_name or not last_name or max(len(first_name), len(last_name)) > 100:
        raise InvalidRegistration("יש להזין שם פרטי ושם משפחה")
    if not re.fullmatch(r"[0-9]{9}", national_id):
        raise InvalidRegistration("יש להזין תעודת זהות בת 9 ספרות")
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise InvalidRegistration("יש להזין כתובת אימייל תקינה")
    if not (8 <= len(password) <= 1024 and any(c.isalpha() for c in password)
            and any(c.isdecimal() for c in password)):
        raise InvalidRegistration("הסיסמה חייבת להכיל לפחות 8 תווים, אותיות ומספרים")
    repository.create_account(first_name, last_name, national_id, email, password)

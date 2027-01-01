"""Core administration policy (#265); no HTTP or database details."""
import re
from uuid import UUID


class AdminForbidden(Exception):
    pass


class AdminUnavailable(Exception):
    pass


class InvalidImport(Exception):
    pass


def validate_user(row):
    allowed = {'first_name', 'last_name', 'national_id', 'email', 'role'}
    if not isinstance(row, dict) or set(row) != allowed:
        raise InvalidImport()
    if not all(isinstance(v, str) for v in row.values()):
        raise InvalidImport()
    row = {k: v.strip() for k, v in row.items()}
    row['email'] = row['email'].lower()
    row['role'] = row['role'].lower()
    if row['role'] not in ('student', 'lecturer', 'teaching_assistant'):
        raise InvalidImport()
    if not all(1 <= len(row[k]) <= 50 for k in ('first_name', 'last_name')):
        raise InvalidImport()
    national_id = row['national_id']
    if not re.fullmatch(r'[0-9]{9}', national_id):
        raise InvalidImport()
    digits = [int(d) * (1 + i % 2) for i, d in enumerate(national_id)]
    if sum(d // 10 + d % 10 for d in digits) % 10:
        raise InvalidImport()
    if len(row['email']) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', row['email']):
        raise InvalidImport()
    return row


def create_user(actor_id, row, repository, invitations):
    """Create Auth+profile together; email delivery is reported separately.

    PostgreSQL's signup trigger provisions the profile in the Auth transaction.
    Delivery failure therefore leaves a consistent account, explicitly marked pending;
    it never causes the importer to pretend that no account was created.
    """
    try:
        row = validate_user(row)
        actor_id = str(UUID(actor_id))
    except (InvalidImport, ValueError, TypeError, AttributeError):
        return {'status': 'invalid'}
    auth_write_attempted = False
    try:
        with repository.authorized(actor_id) as admin:
            conflict = admin.conflict(row['national_id'], row['email'])
            if conflict:
                return {'status': conflict}
            admin.check_import_ready()
            invitations.check_ready()
            try:
                auth_write_attempted = True
                user_id = str(UUID(invitations.create(row, actor_id)))
            except invitations.DuplicateEmail:
                return {'status': 'email_exists'}
            except (ValueError, TypeError, AttributeError):
                return {'status': 'unknown', 'retry_safe': False}
            if not admin.verify_profile(user_id, row):
                return {'status': 'unknown', 'retry_safe': False}
            return {'status': 'created', 'user_id': user_id,
                    'invitation_status': 'sent' if invitations.send(row['email'], user_id) else 'pending'}
    except AdminUnavailable:
        if auth_write_attempted:
            # Auth may have committed even when reconciliation or the DB connection fails.
            return {'status': 'unknown', 'retry_safe': False}
        raise

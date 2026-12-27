"""Supabase Admin API; dedicated server secret, never the public anon key."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID
from app.services.admin_service import AdminUnavailable


class SupabaseInvitations:
    class DuplicateEmail(Exception):
        pass

    def _config(self):
        url = os.getenv('SUPABASE_URL', '').rstrip('/')
        secret = Path('/run/secrets/core_auth_admin_key')
        key = secret.read_text().strip() if secret.exists() else os.getenv('CORE_AUTH_ADMIN_KEY', '')
        redirect = os.getenv('CORE_INVITE_REDIRECT_URL', '')
        if (urlsplit(url).scheme != 'https' or not urlsplit(url).hostname or not key or
                not redirect or urlsplit(redirect).scheme != 'https' or not urlsplit(redirect).hostname):
            raise AdminUnavailable()
        return url, key, redirect

    def check_ready(self):
        self._config()

    def _post(self, path, body, params=None):
        import httpx
        try:
            url, key, _ = self._config()
            response = httpx.post(url + '/auth/v1/' + path,
                headers={'apikey': key, 'Authorization': 'Bearer ' + key}, json=body, params=params, timeout=10)
            data = response.json()
            if not isinstance(data, dict):
                raise AdminUnavailable()
            if not response.is_success:
                if data.get('code') in ('email_exists', 'user_already_exists'):
                    raise self.DuplicateEmail()
                raise AdminUnavailable()
            return data
        except self.DuplicateEmail:
            raise
        except Exception:
            raise AdminUnavailable() from None

    def create(self, row, actor_id):
        # Unlike /invite, create_user doesn't send email. A new unconfirmed account
        # and its profile are committed together before we request any email.
        data = self._post('admin/users', {'email': row['email'], 'email_confirm': False,
            'user_metadata': {k: row[k] for k in ('first_name', 'last_name', 'national_id')},
            'app_metadata': {'moodle_import_role': row['role'], 'moodle_import_actor': actor_id}})
        try:
            user = data.get('user', data)
            if user.get('email', '').lower() != row['email']:
                raise ValueError()
            return str(UUID(user['id']))
        except (KeyError, ValueError, TypeError, AttributeError):
            raise AdminUnavailable() from None

    def send(self, email, expected_id):
        try:
            _, _, redirect = self._config()
            data = self._post('invite', {'email': email}, params={'redirect_to': redirect})
            user = data.get('user', data)
            return str(UUID(user['id'])) == expected_id
        except (AdminUnavailable, self.DuplicateEmail, KeyError, ValueError, TypeError, AttributeError):
            # Account creation must not be repeated after an uncertain email send.
            return False

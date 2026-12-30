"""Real Supabase password authentication with trusted PostgreSQL lockout state."""
from app.data.login_store import login_connection, PostgresLoginStore
from app.data.password_provider import SupabasePasswordProvider
from app.services.auth_service import AccountInactive, AuthenticationUnavailable, InvalidCredentials
from app.services.login_attempts import authenticate_under_lock

ROLES = {'student', 'lecturer', 'teaching_assistant', 'admin'}


class SupabaseAuthRepository:
    def authenticate_with_lockout(self, username: str, password: str, *, max_failures: int) -> dict:
        if max_failures != 3:
            raise AuthenticationUnavailable()
        email = username.strip().lower()
        rejected = False
        provider = SupabasePasswordProvider()
        with login_connection() as connection:
            profile = connection.execute(
                'select id, email from public.profiles where email=%s', (email,)
            ).fetchone()
            if not profile:
                rejected = True
            else:
                try:
                    session = authenticate_under_lock(str(profile['id']), password,
                        provider, PostgresLoginStore(connection), email=profile['email'])
                except InvalidCredentials:
                    # Must commit failed attempts before propagating the rejection.
                    rejected = True
                else:
                    if session['user']['id'] != str(profile['id']):
                        raise AuthenticationUnavailable()
                    # Recheck current role/status after provider authentication.
                    current = connection.execute(
                        "select role, status, coalesce((to_jsonb(profiles)->>'is_2fa_enabled')::boolean,false) as is_2fa_enabled from public.profiles where id=%s for share",
                        (profile['id'],)).fetchone()
                    # Raising here rolls back the counter reset: no session is issued.
                    if not current:
                        raise InvalidCredentials()
                    if current['status'] != 'active':
                        # AB#245: checked after the password, so a wrong password never
                        # reveals the status, and before any session or 2FA code (AB#243).
                        provider.sign_out(session['access_token'])
                        raise AccountInactive()
                    if current['role'] not in ROLES:
                        raise AuthenticationUnavailable()
                    session['user'] = {'id': str(profile['id']), 'username': profile['email'],
                                       'role': current['role']}
                    # A first-factor token for an enrolled account must never leave Core.
                    if current.get('is_2fa_enabled') is True:
                        session['requires_2fa'] = True
        # Connection context has committed; commit failure cannot return a session.
        if rejected:
            raise InvalidCredentials()
        return session

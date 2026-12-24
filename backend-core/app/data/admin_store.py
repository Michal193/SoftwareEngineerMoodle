"""Trusted server database access for admin actions (AB#205, AB#209, AB#212, AB#215).

profiles RLS lets a user read and change only her own row, so admin actions
(looking up existing national IDs, blocking, setting a role after an import)
run here, on the server only. It uses the same server-only database secret as
Adi's login lockout (login_store.py): /run/secrets/login_database_url or the
LOGIN_DATABASE_URL variable exported in the terminal that starts backend-core.
Never expose this connection to the browser.

Every change runs with the admin's id in request.jwt.claims, so Michal's audit
log trigger (AB#206) records the real actor and not just the database user.
"""
import json
import os
import uuid
from contextlib import contextmanager

from app.data.login_store import LOGIN_DATABASE_SECRET
from app.services.user_admin import AccountUnavailable, AdminError

USER_COLUMNS = "id::text as id, first_name, last_name, national_id, email, role, status"


@contextmanager
def admin_connection(actor_id: str | None = None):
    try:
        try:
            dsn = LOGIN_DATABASE_SECRET.read_text().strip()
        except FileNotFoundError:
            dsn = os.getenv("LOGIN_DATABASE_URL", "")
        if not dsn:
            raise AccountUnavailable()
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(dsn, sslmode="require", connect_timeout=5, row_factory=dict_row,
                             options="-c lock_timeout=7000 -c statement_timeout=10000") as connection:
            if actor_id:
                connection.execute("select set_config('request.jwt.claims', %s, true)",
                                   (json.dumps({"sub": actor_id, "role": "admin"}),))
            yield PostgresAdminStore(connection)
    except (AdminError, AccountUnavailable):
        raise
    except Exception:
        # Never put connection details or SQL errors in a public answer.
        raise AccountUnavailable() from None


class PostgresAdminStore:
    def __init__(self, connection):
        self.connection = connection

    def existing_national_ids(self, national_ids: set[str]) -> set[str]:
        if not national_ids:
            return set()
        rows = self.connection.execute(
            "select national_id from public.profiles where national_id = any(%s)",
            (sorted(national_ids),)).fetchall()
        return {row["national_id"] for row in rows}

    def national_id_exists(self, national_id: str) -> bool:
        return bool(self.existing_national_ids({national_id}))

    def email_exists(self, email: str) -> bool:
        return self.connection.execute(
            "select 1 from public.profiles where email = %s", (email.lower(),)).fetchone() is not None

    def user_id_by_email(self, email: str) -> str | None:
        row = self.connection.execute(
            "select id::text as id from public.profiles where email = %s", (email.lower(),)).fetchone()
        return row["id"] if row else None

    def search_users(self, query: str, limit: int = 50) -> list[dict]:
        pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self.connection.execute(
            f"select {USER_COLUMNS} from public.profiles "
            "where email ilike %s or national_id like %s or (first_name || ' ' || last_name) ilike %s "
            "order by last_name, first_name limit %s",
            (pattern, pattern, pattern, limit)).fetchall()

    def get_user(self, user_id: str) -> dict | None:
        try:
            uuid.UUID(user_id)
        except ValueError:
            return None  # not an id at all: "not found", not a server error
        return self.connection.execute(
            f"select {USER_COLUMNS} from public.profiles where id = %s::uuid for update",
            (user_id,)).fetchone()

    def set_status(self, user_id: str, status: str) -> dict | None:
        return self.connection.execute(
            f"update public.profiles set status = %s where id = %s::uuid returning {USER_COLUMNS}",
            (status, user_id)).fetchone()

    def set_role(self, user_id: str, role: str) -> None:
        self.connection.execute("update public.profiles set role = %s where id = %s::uuid",
                                (role, user_id))

    def revoke_sessions(self, user_id: str) -> bool:
        """Sign the user out everywhere (refresh tokens). Best effort: the database
        user may have no rights on the auth schema. The status check on every
        protected request (AB#215) blocks the remaining access token anyway."""
        try:
            with self.connection.transaction():
                self.connection.execute("delete from auth.sessions where user_id = %s::uuid", (user_id,))
            return True
        except Exception:
            return False
